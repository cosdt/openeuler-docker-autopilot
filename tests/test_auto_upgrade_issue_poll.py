from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy" / "auto-upgrade-issue-poll"
SERVICE = DEPLOY / "auto-upgrade-issue-poll.service"
TIMER = DEPLOY / "auto-upgrade-issue-poll.timer"
INSTALL = DEPLOY / "install.sh"
DISPATCH = DEPLOY / "auto-upgrade-issue-poll.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "monitor_auto_upgrade_issues.yml"
DISK_GUARD_DIR = ROOT / "deploy" / "runner-disk-guard"
DISK_GUARD = DISK_GUARD_DIR / "runner-disk-guard.sh"
DISK_GUARD_INSTALL = DISK_GUARD_DIR / "install.sh"


def test_dispatch_script_targets_unified_monitor():
    dispatcher = DISPATCH.read_text(encoding="utf-8")
    workflow = WORKFLOW.read_text(encoding="utf-8")

    assert "monitor_auto_upgrade_issues.yml" in dispatcher
    assert "dispatches" in dispatcher
    assert "/etc/oe-issue-poll/token" in dispatcher
    # 派发的 workflow 必须存在，避免改名后 timer 静默失效。
    assert "name: Watch 【自动升级需求】 GitCode Issues" in workflow


def test_timer_runs_every_60_minutes():
    timer = TIMER.read_text(encoding="utf-8")

    assert "OnCalendar=hourly" in timer
    assert "Unit=auto-upgrade-issue-poll.service" in timer


def test_workflow_does_not_modify_issue_status():
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "update_issue" not in text
    assert "issue_status=" not in text
    assert "reset_issues" not in text
    assert "GITCODE_TOKEN" in text
    assert "annotate_issues" in text
    assert "Annotate requested Issues" in text


def test_workflow_uses_common_intake_and_only_hwy2_timer_dispatches():
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "schedule:" not in text
    assert "issue-intake" in text
    assert "--state-branch autopilot-state" in text
    assert "contents: write" in text


def test_intake_is_manual_only_until_reenabled():
    workflow = WORKFLOW.read_text(encoding="utf-8")
    dispatcher = DISPATCH.read_text(encoding="utf-8")

    assert "scan_pending:" in workflow
    assert "Enforce manual-only trigger" in workflow
    assert "inputs.scan_pending == 'true'" in workflow
    assert "inputs.issue_number != ''" in workflow
    assert 'ENABLE_AUTO_ISSUE_POLL:-false' in dispatcher
    assert "auto issue poll is disabled (manual trigger mode)" in dispatcher


def test_units_and_installer_are_present():
    service = SERVICE.read_text(encoding="utf-8")
    installer = INSTALL.read_text(encoding="utf-8")

    assert "ExecStart=/usr/local/bin/auto-upgrade-issue-poll.sh" in service
    assert "systemctl enable --now auto-upgrade-issue-poll.timer" in installer
    assert "/etc/oe-issue-poll/token" in installer


def test_dispatchers_follow_moved_repository():
    # 仓库迁移 / 改名后 GitHub 用 301 指向新 id；`curl -f` 对 3xx 不报错，
    # 缺 -L 会静默空转（systemd 仍显示 SUCCESS），必须在 curl 上带 -L。
    for path in (DISPATCH, DISK_GUARD):
        text = path.read_text(encoding="utf-8")
        assert "curl -fsSL" in text, path


def test_dispatchers_default_to_the_current_repository():
    # 仓库已迁到 cosdt/；默认 REPO 必须跟着走，否则派发到旧 owner 会 404。
    for path in (DISPATCH, INSTALL, DISK_GUARD, DISK_GUARD_INSTALL):
        text = path.read_text(encoding="utf-8")
        assert 'REPO="${REPO:-cosdt/openeuler-docker-autopilot}"' in text
        assert "opensourceways/" not in text
