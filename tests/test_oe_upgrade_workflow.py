from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
WATCH = ROOT / ".github" / "workflows" / "monitor_oe_upgrade_issues.yml"
WORKER = ROOT / ".github" / "workflows" / "oe_upgrade_worker.yml"
ROUND = ROOT / ".github" / "workflows" / "_create_new_image_rounds.yml"
FINALIZE = ROOT / ".github" / "workflows" / "finalize_issue.yml"


def _load(path):
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def _on(data):
    return data.get("on", data.get(True))


def test_watcher_has_plan_and_deliver_inputs_and_serial_concurrency():
    data = _load(WATCH)
    trigger = _on(data)

    assert set(trigger) == {"workflow_dispatch"}
    inputs = trigger["workflow_dispatch"]["inputs"]
    assert set(inputs) == {
        "tracking_issue_number",
        "oe_version",
        "scope",
        "mode",
        "dispatch_limit",
        "skip_single_arch",
    }
    assert inputs["tracking_issue_number"]["required"] is True
    assert inputs["mode"]["options"] == ["plan", "deliver"]
    job = data["jobs"]["oe-upgrade-advance"]
    assert "ISSUE_POLL_RUNNER_LABELS" in job["runs-on"]
    assert "oe-issue-poll" in job["runs-on"]
    assert data["permissions"] == {"actions": "write", "contents": "read"}
    assert data["concurrency"]["cancel-in-progress"] is False
    text = WATCH.read_text()
    assert "oe-upgrade-advance" in text
    assert "oe_upgrade_worker.yml" in text
    assert "GITCODE_TOKEN" in text
    assert "empty scans open" not in text
    assert "--issue-number" in text


def test_worker_is_one_task_per_run_with_stable_run_name_and_concurrency():
    data = _load(WORKER)
    trigger = _on(data)["workflow_dispatch"]["inputs"]

    assert set(trigger) == {
        "task_spec_json",
        "tracking_issue_number",
        "request_key",
        "base_sha",
        "task_display",
        "x64_runner_labels",
        "arm64_runner_labels",
        "neutral_runner_labels",
    }
    for name in ("x64_runner_labels", "arm64_runner_labels", "neutral_runner_labels"):
        assert trigger[name]["required"] is False
        assert trigger[name]["type"] == "string"
    assert "oe-upgrade / ${{ inputs.task_display }}" == data["run-name"]
    assert "inputs.request_key" in data["concurrency"]["group"]
    assert "inputs.task_display" in data["concurrency"]["group"]
    assert data["concurrency"]["cancel-in-progress"] is False
    assert data["env"]["GIT_COMMIT_NAME"] == "${{ vars.GIT_COMMIT_NAME }}"
    assert data["env"]["GIT_COMMIT_EMAIL"] == "${{ vars.GIT_COMMIT_EMAIL }}"
    text = WORKER.read_text()
    assert "oe-upgrade-prepare" in text
    assert "oe-upgrade-test-prepare" in text
    assert "Validate and reuse existing shared tests" in text
    assert "Reuse or generate shared tests" not in text
    assert "--opencode" in text
    assert text.count("./.github/workflows/_create_new_image_rounds.yml") == 4
    assert "architectures:" in text
    assert "task_key:" in text
    assert "--environment production" in text
    assert "--delivery-mode fork_pr" in text
    assert "--push-repo" not in text
    assert "qq_42020325" not in text
    assert "oe-upgrade-task-finalize" in text

    prepare_steps = {
        step.get("name"): step for step in data["jobs"]["prepare"]["steps"]
    }
    assert "--base-sha" in prepare_steps[
        "Check current business state before expensive work"
    ]["run"]
    deliver_step = next(
        step
        for step in data["jobs"]["deliver"]["steps"]
        if step.get("name") == "Promote stable branch and create PR"
    )
    assert "--source-issue-number" in deliver_step["run"]
    assert "--no-close-related-issue" in deliver_step["run"]
    finalize_step = next(
        step
        for step in data["jobs"]["finalize"]["steps"]
        if step.get("name") == "Write Issue result and WorkerResult"
    )
    assert "oe-upgrade-task-finalize" in finalize_step["run"]
    assert "--base-sha" in finalize_step["run"]
    fail_step = next(
        step
        for step in data["jobs"]["finalize"]["steps"]
        if step.get("name") == "Mark run failed when task did not create a PR"
    )
    assert "needs.prepare.outputs.proceed == 'true'" in fail_step["if"]
    assert "needs.deliver.result != 'success'" in fail_step["if"]
    assert "exit 1" in fail_step["run"]


def test_worker_prepare_outlives_the_doubled_test_agent_chain():
    data = _load(WORKER)

    assert data["jobs"]["prepare"]["timeout-minutes"] == 720


def test_worker_reports_preparation_gate_failures_as_contract():
    data = _load(WORKER)
    prepare = data["jobs"]["prepare"]
    gate = next(
        step
        for step in prepare["steps"]
        if step.get("name") == "Gate and lint prepared candidate"
    )
    finalize = data["jobs"]["finalize"]
    result_step = next(
        step
        for step in finalize["steps"]
        if step.get("name") == "Write Issue result and WorkerResult"
    )

    assert gate["id"] == "gate"
    assert prepare["outputs"]["failure_reason"] == (
        "${{ (steps.gate.outcome == 'failure' || steps.replay_gate.outcome == 'failure') && 'contract' || 'generation' }}"
    )
    assert "needs.prepare.outputs.failure_reason" in result_step["env"]["REASON"]


def test_worker_passes_dynamic_architecture_and_task_namespace_to_rounds():
    data = _load(WORKER)
    for name in ("round-1", "round-2", "round-3", "round-4"):
        call = data["jobs"][name]
        assert call["uses"] == "./.github/workflows/_create_new_image_rounds.yml"
        assert call["with"]["architectures"] == (
            "${{ needs.prepare.outputs.architectures }}"
        )
        assert call["with"]["task_key"] == "${{ needs.prepare.outputs.task_key }}"
        assert "SCENARIO_THREE_X64_RUNNER_LABELS" in call["with"]["x64_runner_labels"]
        assert "SCENARIO_THREE_ARM64_RUNNER_LABELS" in call["with"]["arm64_runner_labels"]
        assert "SCENARIO_THREE_NEUTRAL_RUNNER_LABELS" in call["with"]["neutral_runner_labels"]

    round_data = _load(ROUND)
    assert "task_key" in _on(round_data)["workflow_call"]["inputs"]


def test_worker_runner_labels_follow_scenario_one_style_pools():
    data = _load(WORKER)
    jobs = data["jobs"]

    def _squash(value):
        return " ".join(str(value).split())

    expected = {
        "prepare": "SCENARIO_THREE_X64_RUNNER_LABELS",
        "replay-aarch64": "SCENARIO_THREE_ARM64_RUNNER_LABELS",
        "package-candidate": "SCENARIO_THREE_NEUTRAL_RUNNER_LABELS",
        "release-x86-builders": "SCENARIO_THREE_X64_RUNNER_LABELS",
        "release-arm-builders": "SCENARIO_THREE_ARM64_RUNNER_LABELS",
        "deliver": "SCENARIO_THREE_NEUTRAL_RUNNER_LABELS",
        "finalize": "SCENARIO_THREE_NEUTRAL_RUNNER_LABELS",
    }
    for name, var in expected.items():
        labels = _squash(jobs[name]["runs-on"])
        assert var in labels, name
        assert "oe-image-x86" not in labels, name
        assert "oe-image-arm64" not in labels, name

    assert "oe-upgrade-x64" in _squash(jobs["prepare"]["runs-on"])
    assert "oe-upgrade-arm64" in _squash(jobs["release-arm-builders"]["runs-on"])
    assert "oe-any" in _squash(jobs["package-candidate"]["runs-on"])
    assert "runner.arch == 'ARM64'" in _squash(jobs["package-candidate"]["steps"])
    # 并行调度由每 10 分钟的调度工作流触发，worker finalize 不再唤醒控制器
    assert "gh workflow run" not in _squash(jobs["finalize"]["steps"])
    assert "Wake the activity controller" not in _squash(jobs["finalize"]["steps"])
    assert "urllib.request" not in _squash(jobs["finalize"]["steps"])


def test_finalize_only_entry_rewrites_one_issue_without_rerunning_the_pipeline():
    data = _load(FINALIZE)
    trigger = _on(data)["workflow_dispatch"]["inputs"]

    assert set(trigger) == {
        "issue_number",
        "outcome",
        "pr_url",
        "run_url",
        "failure_summary",
        "summary",
    }
    assert trigger["issue_number"]["required"] is True
    assert trigger["outcome"]["options"] == ["success", "failure"]
    assert set(data["jobs"]) == {"finalize"}
    text = FINALIZE.read_text()
    assert "upgrade-issue-finalize" in text
    assert "openeuler/openeuler-docker-images" in text
    assert "oe-issue-poll" in text
    # 轻量回写：不得重新触发发现/构建/验证链路。
    assert set(_on(data)) == {"workflow_dispatch"}
    assert "gh workflow run" not in text


def test_worker_uses_scenario_one_replay_architecture():
    data = _load(WORKER)
    prepare = data["jobs"]["prepare"]
    prepare_steps = {step.get("name"): step for step in prepare["steps"]}
    replay = data["jobs"]["replay-aarch64"]
    replay_text = yaml.safe_dump(replay, width=10**6)
    prepare_text = yaml.safe_dump(prepare, width=10**6)

    assert "Replay candidate in x86_64 container" in prepare_steps
    x86_replay = prepare_steps["Replay candidate in x86_64 container"]["run"]
    assert "phase1-replay" in x86_replay
    assert "--architecture x86_64" in x86_replay
    assert "--mode generate" in x86_replay
    assert "oe-upgrade-prepare/changes.patch" in x86_replay

    assert replay["needs"] == "prepare"
    assert "SCENARIO_THREE_ARM64_RUNNER_LABELS" in replay["runs-on"]
    assert "./.github/actions/phase1-replay" in replay_text
    assert "phase1-generation-${{ github.run_id }}" in replay_text
    assert "--architecture aarch64" in replay_text
    assert "--mode replay" in replay_text
    assert "phase1-patch1-${{ github.run_id }}" in replay_text
    assert "phase1-generation-${{ github.run_id }}" in prepare_text

    round_one = data["jobs"]["round-1"]
    assert round_one["needs"] == ["prepare", "replay-aarch64"]
    assert "needs.replay-aarch64.result == 'success'" in round_one["if"]
    assert "needs.replay-aarch64.result == 'skipped'" in round_one["if"]


def test_worker_uses_declared_architectures_for_package_and_cleanup():
    data = _load(WORKER)
    package = yaml.safe_dump(data["jobs"]["package-candidate"], width=10**6)

    assert "copy-declared-native-evidence" in package
    assert "candidate-create" in package
    assert "--request-key" in package
    assert "inputs.request_key" in package
    assert "contains(fromJSON(needs.prepare.outputs.architectures), 'x86_64')" in (
        data["jobs"]["release-x86-builders"]["if"]
    )
    assert "contains(fromJSON(needs.prepare.outputs.architectures), 'aarch64')" in (
        data["jobs"]["release-arm-builders"]["if"]
    )
