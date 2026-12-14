"""Generate a missing docker ``test.sh`` with the scenario-one Creator/QA chain.

Scenario two used to delegate a missing functional test to the scenario-four
``testgen_generate`` prompt.  That prompt had no evidence chain, so the
generated assertions often assumed paths, output formats and dependencies the
image did not actually have.  This module reuses the scenario-one
``testcase_creator`` + ``testcase_qa`` protocol (evidence-backed creator plus a
bounded QA review) while keeping scenario-two's delivery semantics: only the
working tree is written, nothing is committed and no PR is opened.

The Creator prompt itself comes from ``testgen-creator.md`` (the存量镜像
prompt), not from the scenario-one ``testcase-creator.md``: the latter requires
``set -euo pipefail`` while the KunpengTest static contract forbids ``set -e``.
The scene-one QA review is kept unchanged, and the static contract report is
fed back to the Creator for a bounded number of repair rounds.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Mapping

from scripts.lib.agent_runtime import (
    AgentRuntimeError,
    is_agent_error,
    run_agent,
    validate_agent_payload,
)
from scripts.lib.generation_pipeline import review_testcase_candidate
from scripts.lib.kunpeng_test_contract import check_test_script
from scripts.lib.stage_common import agent_prompt_file
from scripts.lib.task_spec import TaskSpec

CREATOR_REQUIRED_KEYS = ("success", "files_created")
CREATOR_RESPONSE_KEYS = ("success", "files_created", "command_evidence")

# One initial Creator round plus two static-contract repair rounds.
MAX_CREATOR_ROUNDS = 3


def _finding(code: str, message: str) -> dict[str, str]:
    return {
        "code": code,
        "level": "delivery_stop",
        "owner": "testcase_creator",
        "source": "docker_testcase",
        "message": message,
        "check": "kunpeng_contract",
    }


def _creator_prompt(
    *,
    task: TaskSpec,
    extra_context: str,
    findings: list[dict],
) -> str:
    """Assemble the Creator prompt from the存量镜像 testgen instructions.

    The scenario-one ``testcase-creator.md`` demands ``set -euo pipefail``, which
    the KunpengTest static contract rejects.  ``testgen-creator.md`` is the
    prompt written for exactly this case (existing image, missing test.sh) and
    already forbids ``set -e``.
    """
    instructions = Path(agent_prompt_file("testgen-creator")).read_text(
        encoding="utf-8"
    )
    contract = {
        "package_name": task.app,
        "domain": task.domain,
        "dockerfile_path": (
            f"{task.domain}/{task.app}/{task.version}/{task.os_version}/"
            "Dockerfile"
        ),
        "repo_url": task.source_url,
        "latest_version": task.version,
        "allowed_new_paths": [f"{task.domain}/{task.app}/tests/"],
    }
    sections = [
        instructions.rstrip(),
        "## Immutable task contract",
        json.dumps(contract, ensure_ascii=False, indent=2),
    ]
    if extra_context.strip():
        sections.append(extra_context.strip())
    if findings:
        sections.append("## Static contract report to resolve")
        sections.append(json.dumps(findings, ensure_ascii=False, indent=2))
    sections.append("## Final response contract")
    sections.append(
        "Return a single JSON object with exactly these fields:\n"
        "- `success` (bool): true only after test.sh is written and "
        "self-checked\n"
        "- `package_name` (str)\n"
        "- `test_script_path` (str): "
        f"`{task.domain}/{task.app}/tests/test.sh`\n"
        "- `files_created` (list[str])\n"
        "- `command_evidence` (list): one entry per application command "
        "executed by test.sh, each with non-empty `command` and `semantics`\n"
        "- `summary` (str)\n"
        "- `error` (null or str)\n"
        "Before returning, self-check every one of the 18 hard rules in "
        "testgen-creator.md and record the result in `summary`."
    )
    return "\n\n".join(sections) + "\n"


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

    The Creator runs at most ``MAX_CREATOR_ROUNDS`` times: the first round is
    followed by the scenario-one QA review, every round ends with the KunpengTest
    static contract, and any remaining findings are fed back into the next
    Creator prompt.  Returns structured findings; an empty list means the
    generated script exists and passes the static contract.  Agent runtime
    failures propagate to the caller so each stage keeps its own failure policy.
    """
    workspace = Path(workspace)
    report_dir = Path(report_dir)
    allowed_prefix = f"{task.domain}/{task.app}/tests/"
    test_path = workspace / task.domain / task.app / "tests" / "test.sh"

    _reset_workspace(workspace)
    report_dir.mkdir(parents=True, exist_ok=True)

    findings: list[dict] = []
    static_findings: list[dict] = []

    for round_number in range(1, MAX_CREATOR_ROUNDS + 1):
        # Keep the test.sh produced by the previous round but drop any change
        # the agent made outside the shared tests directory.  A full workspace
        # reset here would delete the script we are trying to repair.
        _restore_outside(workspace, allowed_prefix)

        creator = run_agent(
            executable=Path(executable),
            role="testcase_creator",
            prompt=_creator_prompt(
                task=task,
                extra_context=extra_context,
                findings=static_findings,
            ),
            workspace=workspace,
            api_key=api_key,
            required_keys=CREATOR_REQUIRED_KEYS,
            response_keys=CREATOR_RESPONSE_KEYS,
            timeout=timeout,
        )
        if creator.payload.get("success") is not True:
            _restore_outside(workspace, allowed_prefix)
            return findings + [
                _finding(
                    "testcase_creator.failed",
                    f"{task.app}: testcase_creator did not complete "
                    "successfully",
                )
            ]
        try:
            validate_agent_payload(
                creator.payload, required_keys=CREATOR_RESPONSE_KEYS
            )
        except RuntimeError as error:
            if not is_agent_error(error):
                raise
            _restore_outside(workspace, allowed_prefix)
            return findings + [
                _finding(
                    "testcase_creator.command_evidence",
                    f"{task.app}: testcase_creator command_evidence is "
                    f"invalid: {error}",
                )
            ]

        if round_number == 1:
            # Keep the scenario-one QA review, but only for the first round: it
            # is a bounded review of the initial candidate, not a per-retry
            # static-contract repair loop.
            _restore_outside(workspace, allowed_prefix)
            if test_path.is_file():
                test_path.chmod(test_path.stat().st_mode | 0o111)

            repair_findings: list[dict] = []

            def post_repair_check(payload: Mapping[str, object]) -> None:
                try:
                    validate_agent_payload(
                        payload, required_keys=CREATOR_RESPONSE_KEYS
                    )
                except RuntimeError as error:
                    if not is_agent_error(error):
                        raise
                    repair_findings.append(
                        _finding(
                            "testcase_creator.command_evidence",
                            f"{task.app}: repaired testcase_creator "
                            f"command_evidence is invalid: {error}",
                        )
                    )
                finally:
                    # The repair round may rewrite the Dockerfile or metadata;
                    # only the shared tests directory survives into the upgrade
                    # branch.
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
            findings.extend(repair_findings)

        _restore_outside(workspace, allowed_prefix)
        if not test_path.is_file():
            return findings + [
                _finding(
                    "kunpeng.missing",
                    f"{task.app}: testcase Creator did not write "
                    f"{allowed_prefix}test.sh",
                )
            ]
        test_path.chmod(test_path.stat().st_mode | 0o111)

        static_findings = check_test_script(test_path)
        if not static_findings:
            return findings

    # The contract is still violated after every allowed round: report it
    # instead of pretending the script is deliverable.
    return findings + static_findings
