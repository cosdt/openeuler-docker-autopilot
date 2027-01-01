import subprocess
import os
from pathlib import Path
from unittest import mock

import pytest


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, text=True, capture_output=True
    ).stdout.strip()


def _task():
    from scripts.lib.task_spec import TaskSpec

    return TaskSpec.from_workflow_dispatch(
        {
            "schema_version": 2,
            "scenario": "oe-upgrade",
            "app": "agent",
            "image_name": "kserve-agent",
            "version": "0.15.2",
            "os_version": "26.03-lts",
            "domain": "AI",
            "source_url": "",
            "mdu_path": "AI/kserve/agent",
            "derive_from": "0.15.2/24.03-lts",
            "architectures": ["x86_64"],
        }
    )


def _candidate(tmp_path: Path, *, test: bool):
    repo = tmp_path / "target"
    mdu = repo / "AI" / "kserve" / "agent"
    source = mdu / "0.15.2" / "24.03-lts"
    target = mdu / "0.15.2" / "26.03-lts"
    source.mkdir(parents=True)
    target.mkdir(parents=True)
    (repo / "AI" / "image-list.yml").write_text(
        "images:\n  kserve-agent: kserve/agent\n"
    )
    (mdu / "meta.yml").write_text(
        "0.15.2-oe2403lts:\n"
        "  path: 0.15.2/24.03-lts/Dockerfile\n"
        "  arch: x86_64\n"
    )
    (source / "Dockerfile").write_text("FROM scratch\n")
    _git(repo, "init", "-b", "master")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "fixture")
    base_sha = _git(repo, "rev-parse", "HEAD")
    (target / "Dockerfile").write_text("FROM scratch\n")
    with (mdu / "meta.yml").open("a") as stream:
        stream.write(
            "0.15.2-oe2603lts:\n"
            "  path: 0.15.2/26.03-lts/Dockerfile\n"
            "  arch: x86_64\n"
        )
    if test:
        tests = mdu / "tests"
        tests.mkdir()
        entry = tests / "test.sh"
        entry.write_text("#!/bin/bash\nset -euo pipefail\ntrue\n")
        entry.chmod(0o755)
    return repo, base_sha


def test_existing_nested_mdu_test_is_reused(tmp_path):
    from scripts.lib.oe_upgrade_test_prep import prepare_upgrade_tests

    repo, _base_sha = _candidate(tmp_path, test=True)
    with mock.patch(
        "scripts.lib.oe_upgrade_test_prep.validate_test_contract",
        return_value={"runtime_test_allowed": True},
    ):
        result = prepare_upgrade_tests(
            workspace=repo,
            task=_task(),
            report_path=tmp_path / "reports" / "sanitization.json",
            evidence_dir=tmp_path / "reports",
        )

    assert result.status == "reused-existing"
    assert result.reused_existing is True


def test_existing_test_writes_approved_qa_evidence(tmp_path):
    from scripts.lib.oe_upgrade_test_prep import prepare_upgrade_tests

    repo, _base_sha = _candidate(tmp_path, test=True)
    report_dir = tmp_path / "reports"
    with mock.patch(
        "scripts.lib.oe_upgrade_test_prep.validate_test_contract",
        return_value={"runtime_test_allowed": True},
    ):
        result = prepare_upgrade_tests(
            workspace=repo,
            task=_task(),
            report_path=report_dir / "sanitization.json",
            evidence_dir=report_dir,
        )

    assert result.status == "reused-existing"
    assert (report_dir / "testcase-qa-round1.json").is_file()


def test_missing_test_is_skipped_without_generating_script(tmp_path):
    from scripts.lib.oe_upgrade_test_prep import prepare_upgrade_tests

    repo, _base_sha = _candidate(tmp_path, test=False)
    result = prepare_upgrade_tests(
        workspace=repo,
        task=_task(),
        report_path=tmp_path / "reports" / "sanitization.json",
        evidence_dir=tmp_path / "reports",
    )
    assert result.status == "skipped-missing"
    assert result.reused_existing is False
    assert not (repo / "AI" / "kserve" / "agent" / "tests" / "test.sh").exists()


def test_invalid_existing_test_contract_fails(tmp_path):
    from scripts.lib.oe_upgrade_test_prep import (
        UpgradeTestPreparationError,
        prepare_upgrade_tests,
    )

    repo, _base_sha = _candidate(tmp_path, test=True)
    with mock.patch(
        "scripts.lib.oe_upgrade_test_prep.validate_test_contract",
        return_value={"runtime_test_allowed": False, "errors": ["bad contract"]},
    ):
        with pytest.raises(UpgradeTestPreparationError, match="runtime contract"):
            prepare_upgrade_tests(
                workspace=repo,
                task=_task(),
                report_path=tmp_path / "reports" / "sanitization.json",
                evidence_dir=tmp_path / "reports",
            )


@pytest.mark.skipif(os.name == "nt", reason="requires POSIX executable bit and bash")
def test_existing_test_with_legacy_goss_fixtures_is_reused(tmp_path):
    from scripts.lib.oe_upgrade_test_prep import prepare_upgrade_tests

    repo, _base_sha = _candidate(tmp_path, test=True)
    tests = repo / "AI" / "kserve" / "agent" / "tests"
    (tests / "goss.yaml").write_text("port:\n  tcp:6666:\n    listening: true\n")
    (tests / "goss_wait.yaml").write_text("port:\n  tcp:6666:\n    listening: true\n")

    result = prepare_upgrade_tests(
        workspace=repo,
        task=_task(),
        report_path=tmp_path / "reports" / "sanitization.json",
        evidence_dir=tmp_path / "reports",
    )

    assert result.status == "reused-existing"
    assert result.reused_existing is True
