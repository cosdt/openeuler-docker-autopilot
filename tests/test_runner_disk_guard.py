from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "runner_disk_guard.yml"
SERVICE = ROOT / "deploy" / "runner-disk-guard" / "runner-disk-guard.service"
TIMER = ROOT / "deploy" / "runner-disk-guard" / "runner-disk-guard.timer"
INSTALL = ROOT / "deploy" / "runner-disk-guard" / "install.sh"
DISPATCH = ROOT / "deploy" / "runner-disk-guard" / "runner-disk-guard.sh"


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _on(data):
    return data.get("on", data.get(True))


def test_workflow_has_schedule_and_manual_threshold_inputs():
    data = _load(WORKFLOW)
    trigger = _on(data)

    assert set(trigger) == {"schedule", "workflow_dispatch"}
    assert trigger["schedule"][0]["cron"] == "17 * * * *"
    inputs = trigger["workflow_dispatch"]["inputs"]
    assert inputs["min_free_gib"]["default"] == "70"
    assert inputs["dry_run"]["type"] == "boolean"


def test_matrix_covers_each_primary_runner_once():
    data = _load(WORKFLOW)
    job = data["jobs"]["guard"]

    assert job["strategy"]["max-parallel"] == 5
    assert job["timeout-minutes"] == 20
    matrix = job["strategy"]["matrix"]["include"]
    names = [item["name"] for item in matrix]
    assert names == [
        "oe-issue-poll",
        "oe-fix-amd64",
        "oe-image-x86",
        "oe-fix-arm64",
        "oe-image-arm64",
    ]
    labels = " ".join(item["labels"] for item in matrix)
    for runner in (
        "oe-issue-poll",
        "oe-fix-amd64",
        "oe-image-x86",
        "oe-fix-arm64",
        "oe-image-arm64",
    ):
        assert runner in labels
    assert job["runs-on"] == "${{ fromJSON(matrix.labels) }}"


def test_poll_entry_follows_the_poll_runner_variable():
    # 轮询机从 hwyx86 迁到 hwy2 后，硬编码的 X64 标签会让 Job 永远排在离线的
    # X64 轮询机上；必须与轮询 / 回写 Job 共用同一个 Variable。
    data = _load(WORKFLOW)
    matrix = data["jobs"]["guard"]["strategy"]["matrix"]["include"]
    poll = next(item for item in matrix if item["name"] == "oe-issue-poll")

    assert "vars.ISSUE_POLL_RUNNER_LABELS" in poll["labels"]
    assert '"oe-issue-poll"' in poll["labels"]
    # 取值必须是单行：矩阵值要再经 fromJSON，表达式里不能留换行。
    assert "\n" not in poll["labels"]
    for item in matrix:
        if item["name"] == "oe-issue-poll":
            continue
        assert "vars." not in item["labels"]


def test_concurrency_is_isolated_per_runner():
    # 单一 workflow 级并发组会让一台离线机器的排队 Job 拖住全部机器的巡检。
    data = _load(WORKFLOW)

    assert "concurrency" not in data
    concurrency = data["jobs"]["guard"]["concurrency"]
    assert concurrency["group"] == "runner-disk-guard-${{ matrix.name }}"
    assert concurrency["cancel-in-progress"] is False


def test_below_threshold_cleans_cache_images_and_workdirs():
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "MIN_FREE_GIB" in text
    assert "vars.RUNNER_DISK_MIN_FREE_GIB" in text
    assert "EMERGENCY_FREE_GIB" in text
    assert "vars.RUNNER_DISK_EMERGENCY_MIN_FREE_GIB" in text
    assert "docker buildx prune -af" in text
    assert "docker builder prune -af" in text
    assert "docker image prune -af" in text
    assert "docker container prune -f" in text
    assert "_diag" in text
    # 清理覆盖同机所有 runner 实例的临时目录，且低磁盘时收紧保留窗口。
    assert "/home/*/actions-runner*/_work/_temp" in text
    assert "/opt/*runner*/_work/_temp" in text
    assert "-mtime +\"${temp_age_days}\"" in text
    # 同机另一个实例构建中时，默认跳过全量缓存清理；紧急低磁盘除外。
    assert "running containers detected" in text
    assert "forcing full prune despite running containers" in text
    # 运行超过 24 小时的僵死容器不能一直把 busy 卡在 true。
    assert "age_hours" in text
    assert "removing stale running container" in text
    # 仍低于阈值时输出占用诊断并以失败退出，而不是只发 warning。
    assert "Disk usage diagnostics" in text
    assert "::error::" in text
    assert "exit 1" in text
    # builder 状态卷不会随 run 释放，超过 24 小时的孤儿 builder 要无条件删除。
    assert "until=24h" in text
    assert "docker buildx rm --force" in text
    assert "buildx_buildkit_" in text


def test_units_and_installer_are_present():
    service = SERVICE.read_text(encoding="utf-8")
    timer = TIMER.read_text(encoding="utf-8")
    installer = INSTALL.read_text(encoding="utf-8")
    dispatcher = DISPATCH.read_text(encoding="utf-8")

    assert "ExecStart=/usr/local/bin/runner-disk-guard.sh" in service
    assert "OnCalendar=*:0/30" in timer
    assert "Persistent=true" in timer
    assert "runner_disk_guard.yml" in dispatcher
    assert "dispatches" in dispatcher
    assert "systemctl enable --now runner-disk-guard.timer" in installer
    assert "systemctl restart runner-disk-guard.timer" in installer
    assert "systemctl is-active --quiet runner-disk-guard.timer" in installer
    assert "/etc/oe-issue-poll/token" in installer
