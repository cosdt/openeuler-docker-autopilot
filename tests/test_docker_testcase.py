import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.lib import docker_testcase  # noqa: E402
from scripts.lib.task_spec import TaskSpec  # noqa: E402

_GOOD_SCRIPT = """#!/bin/bash

EXPECTED_VERSION="${EXPECTED_VERSION:?EXPECTED_VERSION is required}"

test_version() {
    local out
    out="$(myapp --version 2>&1 || true)"
    if [ "${out}" = "myapp version ${EXPECTED_VERSION}" ]; then
        echo "PASS: exact version ${out}"
        return 0
    fi
    echo "FAIL: version mismatch"
    return 1
}

main() {
    local failures=0
    test_version || failures=$((failures + 1))
    if [ "${failures}" -eq 0 ]; then
        echo "ALL_TESTS_PASSED"
        return 0
    fi
    echo "TESTS_FAILED: ${failures} failure(s)"
    return 1
}

main "$@"
"""

_BAD_SCRIPT = "#!/bin/bash\nset -e\n" + _GOOD_SCRIPT.split("\n", 1)[1]

_CREATOR_PAYLOAD = {
    "success": True,
    "files_created": ["Database/kvrocks/tests/test.sh"],
    "command_evidence": [
        {
            "command": "kvrocks --version",
            "semantics": "prints the application version",
        }
    ],
}


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


def _make_repo(tmp_path: Path) -> tuple[Path, str]:
    repo = tmp_path / "repo"
    app = repo / "Database" / "kvrocks"
    image = app / "2.16.0" / "24.03-lts-sp4"
    image.mkdir(parents=True)
    (image / "Dockerfile").write_text(
        "FROM openeuler/openeuler:24.03-lts-sp4\nARG VERSION=2.16.0\n",
        encoding="utf-8",
    )
    (app / "README.md").write_text("# kvrocks\n", encoding="utf-8")
    _git(repo, "init", "-b", "main")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "fixture")
    return repo, _git(repo, "rev-parse", "HEAD")


def _task() -> TaskSpec:
    return TaskSpec(
        app="kvrocks",
        version="2.16.0",
        os_version="24.03-lts-sp4",
        domain="Database",
        source_url="https://github.com/apache/kvrocks",
        scenario="version-update",
    )


def _test_path(repo: Path) -> Path:
    return repo / "Database" / "kvrocks" / "tests" / "test.sh"


def _review_result() -> SimpleNamespace:
    return SimpleNamespace(
        fix_rounds=0,
        creator_payload=dict(_CREATOR_PAYLOAD),
    )


def test_success_returns_no_findings(tmp_path: Path) -> None:
    repo, base_sha = _make_repo(tmp_path)
    test_path = _test_path(repo)

    def fake_run_agent(**kwargs):
        test_path.parent.mkdir(parents=True, exist_ok=True)
        test_path.write_text(_GOOD_SCRIPT, encoding="utf-8")
        return SimpleNamespace(payload=dict(_CREATOR_PAYLOAD))

    with (
        mock.patch.object(
            docker_testcase, "run_agent", side_effect=fake_run_agent
        ),
        mock.patch.object(
            docker_testcase,
            "review_testcase_candidate",
            return_value=_review_result(),
        ),
    ):
        findings = docker_testcase.generate_docker_test_script(
            workspace=repo,
            task=_task(),
            base_sha=base_sha,
            report_dir=tmp_path / "reports",
            executable=Path("/bin/true"),
            api_key="secret",
            timeout=600,
        )

    assert findings == []
    assert test_path.is_file()


def test_creator_failure_returns_findings(tmp_path: Path) -> None:
    repo, base_sha = _make_repo(tmp_path)

    with (
        mock.patch.object(
            docker_testcase,
            "run_agent",
            return_value=SimpleNamespace(payload={"success": False}),
        ),
        mock.patch.object(
            docker_testcase, "review_testcase_candidate"
        ) as review,
    ):
        findings = docker_testcase.generate_docker_test_script(
            workspace=repo,
            task=_task(),
            base_sha=base_sha,
            report_dir=tmp_path / "reports",
            executable=Path("/bin/true"),
            api_key="secret",
            timeout=600,
        )

    assert [finding["code"] for finding in findings] == [
        "testcase_creator.failed"
    ]
    review.assert_not_called()


def test_static_contract_failure_returns_findings(tmp_path: Path) -> None:
    repo, base_sha = _make_repo(tmp_path)
    test_path = _test_path(repo)

    def fake_run_agent(**kwargs):
        test_path.parent.mkdir(parents=True, exist_ok=True)
        test_path.write_text(_BAD_SCRIPT, encoding="utf-8")
        return SimpleNamespace(payload=dict(_CREATOR_PAYLOAD))

    with (
        mock.patch.object(
            docker_testcase, "run_agent", side_effect=fake_run_agent
        ),
        mock.patch.object(
            docker_testcase,
            "review_testcase_candidate",
            return_value=_review_result(),
        ),
    ):
        findings = docker_testcase.generate_docker_test_script(
            workspace=repo,
            task=_task(),
            base_sha=base_sha,
            report_dir=tmp_path / "reports",
            executable=Path("/bin/true"),
            api_key="secret",
            timeout=600,
        )

    assert "kunpeng.set_e" in {finding["code"] for finding in findings}


def test_run_agent_uses_the_creator_contract(tmp_path: Path) -> None:
    repo, base_sha = _make_repo(tmp_path)
    test_path = _test_path(repo)
    captured: dict = {}

    def fake_run_agent(**kwargs):
        captured.update(kwargs)
        test_path.parent.mkdir(parents=True, exist_ok=True)
        test_path.write_text(_GOOD_SCRIPT, encoding="utf-8")
        return SimpleNamespace(payload=dict(_CREATOR_PAYLOAD))

    with (
        mock.patch.object(
            docker_testcase, "run_agent", side_effect=fake_run_agent
        ),
        mock.patch.object(
            docker_testcase,
            "review_testcase_candidate",
            return_value=_review_result(),
        ),
    ):
        docker_testcase.generate_docker_test_script(
            workspace=repo,
            task=_task(),
            base_sha=base_sha,
            report_dir=tmp_path / "reports",
            executable=Path("/bin/true"),
            api_key="secret",
            timeout=1234,
        )

    assert captured["role"] == "testcase_creator"
    assert captured["required_keys"] == ("success", "files_created")
    assert captured["response_keys"] == (
        "success",
        "files_created",
        "command_evidence",
    )
    assert captured["timeout"] == 1234


def test_qa_repair_is_rechecked_and_outside_changes_restored(
    tmp_path: Path,
) -> None:
    repo, base_sha = _make_repo(tmp_path)
    test_path = _test_path(repo)
    readme = repo / "Database" / "kvrocks" / "README.md"

    def fake_run_agent(**kwargs):
        test_path.parent.mkdir(parents=True, exist_ok=True)
        test_path.write_text(_BAD_SCRIPT, encoding="utf-8")
        return SimpleNamespace(payload=dict(_CREATOR_PAYLOAD))

    def fake_review(**kwargs):
        # The QA repair round rewrites the test and touches image-owned files.
        test_path.write_text(_GOOD_SCRIPT, encoding="utf-8")
        readme.write_text("dirty\n", encoding="utf-8")
        kwargs["post_repair_check"](dict(_CREATOR_PAYLOAD))
        return SimpleNamespace(
            fix_rounds=1,
            creator_payload=dict(_CREATOR_PAYLOAD),
        )

    with (
        mock.patch.object(
            docker_testcase, "run_agent", side_effect=fake_run_agent
        ),
        mock.patch.object(
            docker_testcase,
            "review_testcase_candidate",
            side_effect=fake_review,
        ),
    ):
        findings = docker_testcase.generate_docker_test_script(
            workspace=repo,
            task=_task(),
            base_sha=base_sha,
            report_dir=tmp_path / "reports",
            executable=Path("/bin/true"),
            api_key="secret",
            timeout=600,
        )

    # The repaired script must be validated again after the QA round.
    assert findings == []
    assert readme.read_text(encoding="utf-8") == "# kvrocks\n"
