from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
MONITOR_PATH = (
    ROOT / ".github" / "workflows" / "monitor_oe_upgrade_issues.yml"
)
WORKER_PATH = ROOT / ".github" / "workflows" / "oe_upgrade_worker.yml"
DISPATCH_PATH = (
    ROOT / ".github" / "workflows" / "dispatch_oe_upgrade_tasks.yml"
)


def _workflow(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _trigger(data: dict) -> dict:
    return data.get("on", data.get(True))


def test_monitor_registration_keeps_the_final_manual_input_contract():
    trigger = _trigger(_workflow(MONITOR_PATH))

    assert "workflow_dispatch" in trigger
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
    assert inputs["mode"]["type"] == "choice"
    assert inputs["mode"]["default"] == "plan"
    assert inputs["mode"]["options"] == ["plan", "deliver"]


def test_monitor_registration_is_fail_closed_and_has_no_side_effects():
    workflow = _workflow(MONITOR_PATH)
    text = MONITOR_PATH.read_text(encoding="utf-8")

    if "registration-only" not in workflow["jobs"]:
        assert "oe-upgrade-advance" in workflow["jobs"]
        return

    assert workflow["permissions"] == {"contents": "read"}
    assert set(workflow["jobs"]) == {"registration-only"}
    assert workflow["jobs"]["registration-only"]["runs-on"] == [
        "self-hosted",
        "Linux",
        "X64",
        "oe-image-x86",
    ]
    assert "exit 2" in text
    for forbidden in (
        "schedule:",
        "repository_dispatch:",
        "secrets.",
        "GITCODE_TOKEN",
        "gh workflow run",
    ):
        assert forbidden not in text


def test_scheduled_oe_upgrade_dispatch_workflow_contract():
    path = ROOT / ".github" / "workflows" / "schedule_oe_upgrade_tasks.yml"
    data = _workflow(path)
    trigger = _trigger(data)

    assert set(trigger) == {"workflow_dispatch"}
    inputs = trigger["workflow_dispatch"]["inputs"]
    assert inputs["dispatch_limit"]["default"] == "1"
    assert inputs["skip_single_arch"]["default"] == "true"
    job = data["jobs"]["dispatch"]
    text = yaml.safe_dump(job, width=10**6)
    assert "dispatch_oe_upgrade_tasks.yml" in text
    assert "monitor_oe_upgrade_issues.yml" not in text
    assert "OE_UPGRADE_TRACKING_ISSUE_NUMBER" in text
    assert "ISSUE_POLL_RUNNER_LABELS" in job["runs-on"]
    assert "ubuntu-latest" not in text





def test_oe_upgrade_dispatch_monitor_contract():
    deploy = ROOT / "deploy" / "oe-upgrade-dispatch"
    script = (deploy / "oe-upgrade-dispatch.sh").read_text(encoding="utf-8")
    service = (deploy / "oe-upgrade-dispatch.service").read_text(encoding="utf-8")
    install = (deploy / "install.sh").read_text(encoding="utf-8")

    assert "oe_upgrade_worker.yml" in script
    assert "TASK_LIST_FILE" in script
    assert "TARGET_RUNNING" in script
    assert "POLL_SECONDS" in script
    assert "task_display" in script
    assert "Type=simple" in service
    assert "Restart=always" in service
    assert "oe-upgrade-dispatch.service" in install
    assert "oe-upgrade-dispatch.timer" in install


def test_manual_dispatcher_workflow_contract():
    data = _workflow(DISPATCH_PATH)
    trigger = _trigger(data)

    assert set(trigger) == {"workflow_dispatch"}
    inputs = trigger["workflow_dispatch"]["inputs"]
    assert set(inputs) == {
        "tracking_issue_number",
        "oe_version",
        "scope",
        "base_sha",
        "dispatch_limit",
        "max_running",
        "skip_single_arch",
    }
    assert inputs["dispatch_limit"]["default"] == "6"
    assert inputs["skip_single_arch"]["default"] == "true"
    assert data["permissions"] == {"actions": "write", "contents": "read"}
    assert data["concurrency"]["cancel-in-progress"] is False
    job = data["jobs"]["dispatch"]
    text = yaml.safe_dump(job, width=10**6)
    assert "oe-upgrade-dispatch" in text
    assert "oe_upgrade_worker.yml" in text
    assert "monitor_oe_upgrade_issues.yml" not in text
    assert "GITCODE_TOKEN" in text
    assert "max_running" in text
    assert "OE_UPGRADE_TRACKING_ISSUE_NUMBER" in text
    assert "ISSUE_POLL_RUNNER_LABELS" in job["runs-on"]
    assert "ubuntu-latest" not in text


def test_worker_registration_keeps_the_final_manual_input_contract():
    trigger = _trigger(_workflow(WORKER_PATH))

    assert set(trigger) == {"workflow_dispatch"}
    inputs = trigger["workflow_dispatch"]["inputs"]
    required = {
        "task_spec_json",
        "tracking_issue_number",
        "request_key",
        "base_sha",
        "task_display",
    }
    optional = {
        "x64_runner_labels",
        "arm64_runner_labels",
        "neutral_runner_labels",
    }
    assert set(inputs) == required | optional
    assert all(inputs[name]["required"] is True for name in required)
    assert all(inputs[name]["required"] is False for name in optional)


def test_worker_registration_is_fail_closed_and_has_no_side_effects():
    workflow = _workflow(WORKER_PATH)
    text = WORKER_PATH.read_text(encoding="utf-8")

    if "registration-only" not in workflow["jobs"]:
        assert "prepare" in workflow["jobs"]
        assert "finalize" in workflow["jobs"]
        return

    assert workflow["permissions"] == {"contents": "read"}
    assert set(workflow["jobs"]) == {"registration-only"}
    assert workflow["jobs"]["registration-only"]["runs-on"] == [
        "self-hosted",
        "Linux",
        "X64",
        "oe-image-x86",
    ]
    assert "exit 2" in text
    for forbidden in (
        "schedule:",
        "repository_dispatch:",
        "secrets.",
        "GITCODE_TOKEN",
        "gh workflow run",
    ):
        assert forbidden not in text
