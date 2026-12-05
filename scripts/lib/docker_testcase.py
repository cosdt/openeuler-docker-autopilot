"""Generate a missing docker ``test.sh`` with the scenario-one Creator/QA chain.

Scenario two used to delegate a missing functional test to the scenario-four
``testgen_generate`` prompt.  That prompt had no evidence chain, so the
generated assertions often assumed paths, output formats and dependencies the
image did not actually have.  This module reuses the scenario-one
``testcase_creator`` + ``testcase_qa`` protocol (evidence-backed creator plus a
bounded QA review) while keeping scenario-two's delivery semantics: only the
working tree is written, nothing is committed and no PR is opened.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Mapping

from scripts.lib.agent_runtime import (
    AgentRuntimeError,
    run_agent,
    validate_agent_payload,
)
from scripts.lib.generation_pipeline import (
    build_role_prompt,
    review_testcase_candidate,
)
from scripts.lib.kunpeng_test_contract import check_test_script
from scripts.lib.task_spec import TaskSpec

CREATOR_REQUIRED_KEYS = ("success", "files_created")
CREATOR_RESPONSE_KEYS = ("success", "files_created", "command_evidence")


def _finding(code: str, message: str) -> dict[str, str]:
    return {
        "code": code,
        "level": "delivery_stop",
        "owner": "testcase_creator",
        "source": "docker_testcase",
        "message": message,
        "check": "kunpeng_contract",
    }


def _git(workspace: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(workspace), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _reset_workspace(workspace: Path) -> None:
    """Drop leftover changes so the creator starts from the committed baseline."""
    _git(workspace, "checkout", "--", ".")
    _git(workspace, "clean", "-fd")


def _changed_paths(workspace: Path) -> set[str]:
    output = _git(workspace, "status", "--porcelain").stdout.splitlines()
    paths: set[str] = set()
    for line in output:
        entry = line[3:].strip().strip('"')
        if entry:
            paths.add(entry)
    return paths


def _restore_outside(workspace: Path, allowed_prefix: str) -> None:
    """Keep only changes below ``allowed_prefix`` (the shared tests directory)."""
    for path in sorted(_changed_paths(workspace)):
        if path == allowed_prefix.rstrip("/") or path.startswith(allowed_prefix):
            continue
        _git(workspace, "checkout", "--", path)
        _git(workspace, "clean", "-fd", "--", path)


def generate_docker_test_script(
    *,
    workspace: Path,
    task: TaskSpec,
    base_sha: str,
    report_dir: Path,
    executable: Path,
    api_key: str,
    timeout: int,
    extra_context: str = "",
) -> list[dict]:
    """Create ``{domain}/{app}/tests/test.sh`` through Creator + QA.

    Returns structured findings; an empty list means the generated script
    exists and passes the KunpengTest static contract.  Agent runtime failures
    propagate to the caller so each stage keeps its own failure policy.
    """
    workspace = Path(workspace)
    report_dir = Path(report_dir)
    allowed_prefix = f"{task.domain}/{task.app}/tests/"
    test_path = workspace / task.domain / task.app / "tests" / "test.sh"

    _reset_workspace(workspace)
    report_dir.mkdir(parents=True, exist_ok=True)

    prompt = build_role_prompt(
        role="testcase_creator", task=task, base_sha=base_sha
    )
    if extra_context.strip():
        prompt += "\n\n" + extra_context.strip() + "\n"

    creator = run_agent(
        executable=Path(executable),
        role="testcase_creator",
        prompt=prompt,
        workspace=workspace,
        api_key=api_key,
        required_keys=CREATOR_REQUIRED_KEYS,
        response_keys=CREATOR_RESPONSE_KEYS,
        timeout=timeout,
    )
    if creator.payload.get("success") is not True:
        _restore_outside(workspace, allowed_prefix)
        return [
            _finding(
                "testcase_creator.failed",
                f"{task.app}: testcase_creator did not complete successfully",
            )
        ]
    try:
        validate_agent_payload(
            creator.payload, required_keys=CREATOR_RESPONSE_KEYS
        )
    except AgentRuntimeError as error:
        _restore_outside(workspace, allowed_prefix)
        return [
            _finding(
                "testcase_creator.command_evidence",
                f"{task.app}: testcase_creator command_evidence is invalid: "
                f"{error}",
            )
        ]

    _restore_outside(workspace, allowed_prefix)
    if test_path.is_file():
        test_path.chmod(test_path.stat().st_mode | 0o111)

    repair_findings: list[dict] = []

    def post_repair_check(payload: Mapping[str, object]) -> None:
        try:
            validate_agent_payload(
                payload, required_keys=CREATOR_RESPONSE_KEYS
            )
        except AgentRuntimeError as error:
            repair_findings.append(
                _finding(
                    "testcase_creator.command_evidence",
                    f"{task.app}: repaired testcase_creator command_evidence "
                    f"is invalid: {error}",
                )
            )
        finally:
            # The repair round may rewrite the Dockerfile or metadata; only
            # the shared tests directory survives into the upgrade branch.
            _restore_outside(workspace, allowed_prefix)
        if test_path.is_file():
            test_path.chmod(test_path.stat().st_mode | 0o111)

    review_testcase_candidate(
        agent_runner=run_agent,
        executable=Path(executable),
        workspace=workspace,
        report_dir=report_dir,
        task=task,
        base_sha=base_sha,
        api_key=api_key,
        creator_payload=creator.payload,
        post_repair_check=post_repair_check,
    )

    _restore_outside(workspace, allowed_prefix)
    if not test_path.is_file():
        return repair_findings + [
            _finding(
                "kunpeng.missing",
                f"{task.app}: testcase Creator did not write "
                f"{allowed_prefix}test.sh",
            )
        ]
    test_path.chmod(test_path.stat().st_mode | 0o111)
    return repair_findings + check_test_script(test_path)
