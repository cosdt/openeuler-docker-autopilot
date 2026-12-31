from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.harness import phase1_replay  # noqa: E402
from scripts.lib import container_replay  # noqa: E402
from scripts.lib.container_replay import ReplayOutcome  # noqa: E402
from scripts.lib.task_spec import TaskSpec  # noqa: E402


def _task():
    return TaskSpec.from_workflow_dispatch(
        {
            "app": "demo",
            "version": "1.2.3",
            "os_version": "24.03-lts-sp4",
            "domain": "Database",
            "source_url": "https://github.com/acme/demo",
        }
    )


def _prompt(mode: str) -> str:
    return phase1_replay._build_prompt(
        task=_task(),
        dockerfile_text="FROM openeuler/openeuler:24.03-lts-sp4\n",
        test_script_text="",
        session={
            "staging": Path("/tmp/staging"),
            "container": "oe-phase1-replay-demo-1",
            "output_dockerfile": Path("/tmp/final-Dockerfile"),
            "build_log": Path("/tmp/build-log.md"),
            "arch": "aarch64",
        },
        supporting=[],
        mode=mode,
        arch="aarch64",
        findings=None,
    )


def test_generate_and_replay_prompts_differ():
    generate = _prompt("generate")
    replay = _prompt("replay")

    assert "逐条执行" in generate
    assert "Dual-arch replay" not in generate
    assert "已在 x86_64 的容器里逐条重放通过" in replay
    assert "只修复与架构相关的问题" in replay
    assert "Container build verification" in replay
    assert "docker run --entrypoint bash <image> test.sh" in generate
    assert "Service tests must start the application themselves" in generate
    assert "docker run --entrypoint bash <image> test.sh" in replay
    assert "Service tests must start the application themselves" in replay


def test_oe_upgrade_replay_uses_target_base_contract_and_scenario_three_prompt():
    from scripts.lib.task_spec import TaskSpec

    task = TaskSpec.from_workflow_dispatch(
        {
            "schema_version": 2,
            "scenario": "oe-upgrade",
            "app": "redis",
            "image_name": "redis",
            "version": "8.2.1",
            "os_version": "26.03-lts",
            "domain": "Database",
            "source_url": "",
            "mdu_path": "Database/redis",
            "derive_from": "8.2.1/24.03-lts-sp4",
            "architectures": ["x86_64", "aarch64"],
        }
    )
    prompt = phase1_replay._build_prompt(
        task=task,
        dockerfile_text="FROM openeuler/openeuler:26.03-lts\n",
        test_script_text="",
        session={
            "staging": Path("/tmp/staging"),
            "container": "oe-phase1-replay-redis-1",
            "output_dockerfile": Path("/tmp/final-Dockerfile"),
            "build_log": Path("/tmp/build-log.md"),
            "arch": "aarch64",
        },
        supporting=[],
        mode="replay",
        arch="aarch64",
        findings=None,
    )
    assert "openEuler upgrade replay constraints" in prompt
    assert "26.03-lts" in prompt

    ok = phase1_replay._review_candidate(
        task=task,
        supporting=[],
        candidate="FROM openeuler/openeuler:26.03-lts\n",
        payload={},
    )
    assert ok.findings == []
    missing_base = phase1_replay._review_candidate(
        task=task,
        supporting=[],
        candidate="FROM openeuler/openeuler:24.03-lts-sp4\n",
        payload={},
    )
    assert any("目标 openEuler 基础镜像" in item for item in missing_base.findings)


def test_replay_rejects_agent_declared_unbuildable_arch(tmp_path):
    def fake_run_agent(**kwargs):
        return SimpleNamespace(
            payload={
                "success": False,
                "dockerfile": "FROM openeuler/openeuler:24.03-lts-sp4\n",
                "summary": "no aarch64 package",
            }
        )

    with (
        mock.patch.object(container_replay, "run_agent", fake_run_agent),
        mock.patch.object(container_replay.ai_provider, "api_key", return_value="k"),
        mock.patch.object(container_replay, "read_agent_file", return_value=None),
        mock.patch.object(container_replay, "reset_workspace"),
        mock.patch.dict(os.environ, {"OPENCODE_BIN": sys.executable}),
    ):
        with pytest.raises(container_replay.ReplayRejectedError):
            container_replay.run_container_rounds(
                repo_dir=tmp_path,
                task=_task(),
                dockerfile_text="FROM openeuler/openeuler:24.03-lts-sp4\n",
                test_script_text="",
                evidence={},
                instructions="",
                session={
                    "staging": tmp_path / "staging",
                    "container": "c",
                    "output_dockerfile": tmp_path / "final-Dockerfile",
                    "build_log": tmp_path / "build-log.md",
                    "arch": "aarch64",
                },
                mode="replay",
                arch="aarch64",
                supporting=[],
                upstream_evidence_payload=None,
                prompt_builder=lambda **kwargs: "prompt",
                review_candidate=lambda candidate, payload: container_replay.CandidateReview(
                    findings=[]
                ),
                role="image_creator",
                required_keys=("success", "dockerfile", "summary"),
                unavailable_handler=phase1_replay._reject,
            )


def test_replay_feeds_findings_back_to_the_next_round(tmp_path):
    prompts: list[str] = []

    def fake_run_agent(**kwargs):
        prompts.append(kwargs["prompt"])
        if len(prompts) == 1:
            return SimpleNamespace(
                payload={
                    "success": True,
                    "dockerfile": "FROM scratch\n",
                    "summary": "bad",
                }
            )
        return SimpleNamespace(
            payload={
                "success": True,
                "dockerfile": (
                    "FROM openeuler/openeuler:24.03-lts-sp4\n"
                    "ARG VERSION=1.2.3\n"
                ),
                "summary": "ok",
            }
        )

    def review(candidate, payload):
        findings = [] if "ARG VERSION" in candidate else ["missing version"]
        return container_replay.CandidateReview(findings=findings)

    with (
        mock.patch.object(container_replay, "run_agent", fake_run_agent),
        mock.patch.object(container_replay.ai_provider, "api_key", return_value="k"),
        mock.patch.object(container_replay, "read_agent_file", return_value=None),
        mock.patch.object(container_replay, "reset_workspace"),
        mock.patch.dict(os.environ, {"OPENCODE_BIN": sys.executable}),
    ):
        outcome = container_replay.run_container_rounds(
            repo_dir=tmp_path,
            task=_task(),
            dockerfile_text="FROM openeuler/openeuler:24.03-lts-sp4\n",
            test_script_text="",
            evidence={},
            instructions="",
            session={
                "staging": tmp_path / "staging",
                "container": "c",
                "output_dockerfile": tmp_path / "final-Dockerfile",
                "build_log": tmp_path / "build-log.md",
                "arch": "x86_64",
            },
            mode="generate",
            arch="x86_64",
            supporting=[],
            upstream_evidence_payload=None,
            prompt_builder=lambda *, findings: json.dumps(findings or []),
            review_candidate=review,
            role="image_creator",
            required_keys=("success", "dockerfile", "summary"),
        )

    assert "ARG VERSION" in outcome.dockerfile
    assert json.loads(prompts[1]) == ["missing version"]


def test_run_writes_cumulative_patch_against_base_sha(tmp_path):
    repo = tmp_path / "target"
    image = repo / "Database" / "demo" / "1.2.3" / "24.03-lts-sp4"
    image.mkdir(parents=True)
    dockerfile = image / "Dockerfile"
    dockerfile.write_text(
        "FROM openeuler/openeuler:24.03-lts-sp4\n", encoding="utf-8"
    )
    _git(repo, "init")
    _git(repo, "config", "user.name", "t")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    base_sha = _git(repo, "rev-parse", "HEAD").stdout.strip()

    dockerfile.write_text(
        "FROM openeuler/openeuler:24.03-lts-sp4\nARG VERSION=1.2.3\n",
        encoding="utf-8",
    )
    task_spec = tmp_path / "task-spec.json"
    task_spec.write_text(_task().to_json(), encoding="utf-8")
    patch_out = tmp_path / "changes.patch"

    def fake_rounds(**kwargs):
        return ReplayOutcome(
            dockerfile=(
                "FROM openeuler/openeuler:24.03-lts-sp4\n"
                "ARG VERSION=1.2.3\n"
                "RUN echo arm\n"
            ),
            test_script=None,
            supporting_updates={},
            payload={"success": True},
        )

    with mock.patch.object(phase1_replay, "run_container_rounds", fake_rounds):
        phase1_replay.run(
            workspace=repo,
            task_spec_path=task_spec,
            base_sha=base_sha,
            architecture="aarch64",
            mode="replay",
            patch_out=patch_out,
            report_dir=tmp_path / "reports",
        )

    patch = patch_out.read_text(encoding="utf-8", errors="replace")
    assert "ARG VERSION=1.2.3" in patch
    assert "RUN echo arm" in patch
    report = json.loads(
        (tmp_path / "reports" / "replay-aarch64.json").read_text()
    )
    assert report["status"] == "passed"
    assert report["committed"] is True
    assert report["pushed"] is False


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    )

def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "target"
    image = repo / "Database" / "demo" / "1.2.3" / "24.03-lts-sp4"
    image.mkdir(parents=True)
    (image / "Dockerfile").write_text(
        "FROM openeuler/openeuler:24.03-lts-sp4\n", encoding="utf-8"
    )
    _git(repo, "init")
    _git(repo, "config", "user.name", "t")
    _git(repo, "config", "user.email", "t@example.com")
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "base")
    return repo


def test_stage_worktree_keeps_scratch_out_of_the_commit(tmp_path):
    repo = _init_repo(tmp_path)
    scratch = repo / ".oe-scratch" / "phonopy-4.14.0"
    scratch.mkdir(parents=True)
    (scratch / "setup.py").write_text("x\n", encoding="utf-8")
    (repo / "Database" / "demo" / "1.2.3" / "24.03-lts-sp4" / "Dockerfile").write_text(
        "FROM openeuler/openeuler:24.03-lts-sp4\nARG V=1\n", encoding="utf-8"
    )

    phase1_replay._stage_worktree(repo)

    staged = _git(repo, "diff", "--cached", "--name-only").stdout.splitlines()
    assert not [path for path in staged if path.startswith(".oe-scratch")]
    assert any(path.endswith("Dockerfile") for path in staged)


def test_stage_worktree_survives_a_scratch_dir_that_no_longer_exists(tmp_path):
    repo = _init_repo(tmp_path)
    scratch = repo / ".oe-scratch"
    scratch.mkdir()
    (scratch / "tracked.txt").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "-f", "--", ".oe-scratch")
    _git(repo, "commit", "-m", "tracked scratch")
    # Agent 在重放结束时清掉 scratch：已跟踪目录整体消失。
    (scratch / "tracked.txt").unlink()
    scratch.rmdir()

    # 旧写法在这里会因 pathspec 不匹配直接抛 CalledProcessError。
    phase1_replay._stage_worktree(repo)
    _git(repo, "commit", "-m", "stage")

    tracked = _git(repo, "ls-tree", "-r", "--name-only", "HEAD").stdout.splitlines()
    assert not [path for path in tracked if path.startswith(".oe-scratch")]


def test_git_failure_surfaces_the_real_error_instead_of_swallowing_it(tmp_path):
    repo = _init_repo(tmp_path)

    with pytest.raises(subprocess.CalledProcessError) as excinfo:
        phase1_replay._git(repo, "rev-parse", "--verify", "no-such-ref")

    message = str(excinfo.value.stderr)
    assert "git rev-parse" in message
    assert "failed:" in message
    assert message.strip().endswith("Needed a single revision")

_COMPLIANT_SCRIPT = """#!/bin/bash
set -uo pipefail

: "${EXPECTED_VERSION:?EXPECTED_VERSION is required}"

test_version() {
    local out
    if ! out="$(printf '%s' "${EXPECTED_VERSION}")"; then
        printf 'FAIL: cannot read version\\n' >&2
        return 1
    fi
    if [ "${out}" != "${EXPECTED_VERSION}" ]; then
        printf 'FAIL: version mismatch\\n' >&2
        return 1
    fi
    printf 'PASS: version %s\\n' "${out}"
}

main() {
    local failures=0
    test_version || failures=$((failures + 1))
    if (( failures > 0 )); then
        printf 'TESTS_FAILED: %s\\n' "${failures}" >&2
        return 1
    fi
}

main "$@"
"""


def _kunpeng_findings(script: str) -> list[str]:
    return [
        finding
        for finding in container_replay.validate_test_script(script)
        if finding.startswith("kunpeng.")
    ]


def test_kunpeng_contract_accepts_a_compliant_script():
    assert _kunpeng_findings(_COMPLIANT_SCRIPT) == []


def test_kunpeng_contract_rejects_set_e_before_delivery():
    # The target CI rejects `set -euo pipefail`, which is exactly what a
    # delivered mongodb test.sh had; catching it here keeps the PR CI green.
    broken = _COMPLIANT_SCRIPT.replace("set -uo pipefail", "set -euo pipefail")

    findings = _kunpeng_findings(broken)

    assert any("kunpeng.set_e" in finding for finding in findings), findings
