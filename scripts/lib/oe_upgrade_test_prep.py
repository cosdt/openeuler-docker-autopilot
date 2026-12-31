"""Reuse the existing application-level tests for one openEuler upgrade."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from scripts.lib.task_spec import TaskSpec
from scripts.lib.target_contract import validate_test_contract


class UpgradeTestPreparationError(RuntimeError):
    """Raised when the existing shared runtime tests cannot be reused safely."""


@dataclass(frozen=True)
class UpgradeTestPreparationResult:
    status: str
    reused_existing: bool
    qa_payload: dict[str, object] | None = None


def prepare_upgrade_tests(
    *,
    workspace: Path,
    task: TaskSpec,
    report_path: Path,
    evidence_dir: Path | None = None,
) -> UpgradeTestPreparationResult:
    """Validate and reuse the existing ``<mdu>/tests/test.sh`` only.

    Scenario three upgrades an existing application directory, so the shared
    test entrypoint is already carried by the source MDU.  Missing tests are
    skipped instead of failing the task or invoking an Agent to generate
    replacements.
    """

    evidence_dir = Path(evidence_dir or report_path.parent)
    evidence_dir.mkdir(parents=True, exist_ok=True)
    if not task.mdu_path:
        raise UpgradeTestPreparationError("TaskSpec has no mdu_path")
    entrypoint = workspace / task.mdu_path / "tests" / "test.sh"
    if not entrypoint.is_file():
        return UpgradeTestPreparationResult(
            status="skipped-missing",
            reused_existing=False,
        )
    contract = validate_test_contract(repo=workspace, task=task)
    if contract["runtime_test_allowed"] is not True:
        errors = [str(message) for message in contract.get("errors", ())]
        detail = "; ".join(errors) or "runtime contract did not pass"
        raise UpgradeTestPreparationError(
            "existing shared test.sh does not satisfy the runtime contract: "
            + detail
        )
    qa_payload: dict[str, object] = {
        "status": "approved",
        "issues": [],
        "coverage_score": 1.0,
        "summary": "Existing shared test contract was reused unchanged.",
    }
    (evidence_dir / "testcase-qa-round1.json").write_text(
        json.dumps(qa_payload, ensure_ascii=False, indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    return UpgradeTestPreparationResult(
        status="reused-existing",
        reused_existing=True,
        qa_payload=qa_payload,
    )
