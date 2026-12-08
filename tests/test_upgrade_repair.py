"""场景二失败修复单测（不联网、不调用真实 Agent、不执行 git）。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.harness import upgrade_repair  # noqa: E402
from scripts.lib import container_replay  # noqa: E402
from scripts.lib.task_spec import TaskSpec  # noqa: E402


class CollectEvidenceTest(unittest.TestCase):
    def test_failed_report_and_log_tail_are_collected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "x86_64.json").write_text(
                json.dumps({"status": "passed", "architecture": "x86_64"}),
                encoding="utf-8",
            )
            (root / "aarch64.json").write_text(
                json.dumps(
                    {
                        "status": "failed",
                        "architecture": "aarch64",
                        "failed_stage": "test_sh",
                        "failures": [
                            {
                                "check": "runtime_test",
                                "stage": "test_sh",
                                "failure": "FATAL: backend did not become ready",
                                "failure_details": {"readiness_mode": "default_start"},
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            diagnostics = root / "diagnostics"
            diagnostics.mkdir()
            (diagnostics / "test-runtime.docker.log").write_text(
                "model download started\nmodel download took 159s\n",
                encoding="utf-8",
            )

            evidence = upgrade_repair.collect_evidence([root, root / "absent"])

        self.assertEqual(len(evidence["failures"]), 1)
        failure = evidence["failures"][0]
        self.assertEqual(failure["architecture"], "aarch64")
        self.assertEqual(failure["stage"], "test_sh")
        self.assertIn("did not become ready", failure["failure"])
        self.assertEqual(len(evidence["reports"]), 2)
        self.assertEqual(evidence["logs"][0]["path"], "test-runtime.docker.log")
        self.assertIn("159s", evidence["logs"][0]["tail"])

    def test_missing_evidence_still_yields_a_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            evidence = upgrade_repair.collect_evidence([Path(tmp) / "absent"])

        self.assertEqual(len(evidence["failures"]), 1)
        self.assertEqual(evidence["failures"][0]["stage"], "unknown")
        self.assertEqual(evidence["logs"], [])


class RepairPromptTest(unittest.TestCase):
    def test_prompt_carries_branch_files_failures_and_instructions(self) -> None:
        task = TaskSpec(
            app="demo",
            version="1.2.3",
            os_version="24.03-lts-sp4",
            domain="Database",
            source_url="https://github.com/acme/demo",
            scenario="version-update",
        )
        prompt = upgrade_repair.build_repair_prompt(
            task=task,
            dockerfile_text=(
                "FROM openeuler/openeuler:24.03-lts-sp4\nARG VERSION=1.2.3\n"
            ),
            test_script_text="#!/bin/bash\nset -euo pipefail\ntest -f /app\n",
            evidence={
                "reports": ["aarch64.json: status=failed architecture=aarch64"],
                "failures": [
                    {
                        "architecture": "aarch64",
                        "stage": "test_sh",
                        "check": "runtime_test",
                        "failure": "backend did not become ready",
                        "details": {},
                    }
                ],
                "logs": [{"path": "test-runtime.docker.log", "tail": "159s"}],
            },
            instructions="把首次启动的模型预热放到构建期",
        )

        self.assertIn("Repair mode", prompt)
        self.assertIn("ARG VERSION=1.2.3", prompt)
        self.assertIn("test -f /app", prompt)
        self.assertIn("backend did not become ready", prompt)
        self.assertIn("test-runtime.docker.log", prompt)
        self.assertIn("把首次启动的模型预热放到构建期", prompt)
        self.assertIn('"test_script"', prompt)
        self.assertIn("Final response contract", prompt)

    def test_prompt_requires_in_container_replay(self) -> None:
        task = TaskSpec(
            app="demo",
            version="1.2.3",
            os_version="24.03-lts-sp4",
            domain="Database",
            source_url="https://github.com/acme/demo",
            scenario="version-update",
        )
        prompt = upgrade_repair.build_repair_prompt(
            task=task,
            dockerfile_text="FROM openeuler/openeuler:24.03-lts-sp4\n",
            test_script_text="",
            evidence={"reports": [], "failures": [], "logs": []},
            instructions="",
            session={
                "staging": Path("/tmp/session/context"),
                "container": "oe-upgrade-demo",
                "output_dockerfile": Path("/tmp/session/final-Dockerfile"),
                "build_log": Path("/tmp/session/build-log.md"),
                "arch": "x86_64",
            },
        )

        self.assertIn("Container build verification", prompt)
        self.assertIn("oe-upgrade-demo", prompt)
        self.assertIn("docker exec", prompt)
        # 修复轮在 x86_64 上跑，但失败证据可能来自 arm64
        self.assertIn("架构中立", prompt)

    def test_replay_prompt_targets_aarch64_without_failure_evidence(self) -> None:
        task = TaskSpec(
            app="demo",
            version="1.2.3",
            os_version="24.03-lts-sp4",
            domain="Database",
            source_url="https://github.com/acme/demo",
            scenario="version-update",
        )
        prompt = upgrade_repair.build_repair_prompt(
            task=task,
            dockerfile_text="FROM openeuler/openeuler:24.03-lts-sp4\n",
            test_script_text="",
            evidence={"reports": [], "failures": [], "logs": []},
            instructions="",
            session={
                "staging": Path("/tmp/session/context"),
                "container": "oe-upgrade-demo-replay",
                "output_dockerfile": Path("/tmp/session/final-Dockerfile"),
                "build_log": Path("/tmp/session/build-log.md"),
                "arch": "aarch64",
            },
            mode="replay",
            arch="aarch64",
        )

        # 重放模式不按失败证据修复，也不覆盖另一架构已验证的步骤
        self.assertIn("Dual-arch replay mode (aarch64)", prompt)
        self.assertIn("只修复架构相关问题", prompt)
        self.assertIn("Container build verification", prompt)
        self.assertIn("当前 runner 架构是 `aarch64`", prompt)
        self.assertNotIn("## Repair mode", prompt)
        self.assertNotIn("Validation evidence from the failed run", prompt)


class TestScriptCheckTest(unittest.TestCase):
    def test_script_without_shebang_is_rejected(self) -> None:
        findings = upgrade_repair._validate_test_script("echo hi\n")

        self.assertTrue(findings)

    def test_empty_script_is_rejected(self) -> None:
        findings = upgrade_repair._validate_test_script("   \n")

        self.assertTrue(findings)


class ReplayUnavailableTest(unittest.TestCase):
    def test_replay_honors_agent_success_false(self) -> None:
        task = TaskSpec(
            app="demo",
            version="1.2.3",
            os_version="24.03-lts-sp4",
            domain="Database",
            source_url="https://github.com/acme/demo",
            scenario="version-update",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            session = {
                "staging": root / "staging",
                "container": "oe-upgrade-demo-replay",
                "output_dockerfile": root / "final-Dockerfile",
                "build_log": root / "build-log.md",
                "arch": "aarch64",
            }

            def fake_run_agent(**kwargs):
                return SimpleNamespace(
                    payload={
                        "success": False,
                        "dockerfile": "FROM openeuler/openeuler:24.03-lts-sp4\n",
                        "summary": "no aarch64 build upstream",
                        "error": "no aarch64",
                        "app_note": "note",
                    }
                )

            with (
                mock.patch.object(container_replay, "run_agent", fake_run_agent),
                mock.patch.object(
                    upgrade_repair.ai_provider, "api_key", return_value="k"
                ),
                mock.patch.object(
                    container_replay, "read_agent_file", return_value=None
                ),
                mock.patch.object(container_replay, "reset_workspace"),
                mock.patch.dict(
                    os.environ, {"OPENCODE_BIN": sys.executable}
                ),
            ):
                with self.assertRaises(
                    upgrade_repair.ReplayUnavailableError
                ) as ctx:
                    upgrade_repair._repair_files(
                        repo_dir=root / "repo",
                        task=task,
                        dockerfile_text=(
                            "FROM openeuler/openeuler:24.03-lts-sp4\n"
                        ),
                        test_script_text="",
                        evidence={"reports": [], "failures": [], "logs": []},
                        instructions="",
                        session=session,
                        mode="replay",
                        arch="aarch64",
                    )

        self.assertEqual(ctx.exception.app_note, "note")


class BranchFallbackTest(unittest.TestCase):
    def test_repair_falls_back_to_the_audit_branch(self) -> None:
        """审计链路的分支是 auto/image-audit/<app>/<version>，也要能修。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            dockerfile = (
                "FROM openeuler/openeuler:24.03-lts-sp4\n"
                "ARG VERSION=1.2.3\n"
            )
            version_dir = repo / "Database" / "demo" / "1.2.3" / "24.03-lts-sp4"
            version_dir.mkdir(parents=True)
            (version_dir / "Dockerfile").write_text(dockerfile, encoding="utf-8")
            task_spec_in = root / "in" / "task-spec.json"
            task_spec_in.parent.mkdir()
            task_spec_in.write_text(
                json.dumps(
                    {
                        "app": "demo",
                        "version": "1.2.3",
                        "os_version": "24.03-lts-sp4",
                        "domain": "Database",
                        "source_url": "https://github.com/acme/demo",
                        "scenario": "version-update",
                    }
                ),
                encoding="utf-8",
            )
            fetched: list[str] = []
            checked_out: list[str] = []

            def fake_git(_repo, *args, check=True):
                if args and args[0] == "fetch":
                    refspec = args[-1]
                    fetched.append(refspec)
                    # 只有审计分支存在
                    return SimpleNamespace(
                        returncode=0 if "image-audit" in refspec else 128,
                        stdout="",
                        stderr="fatal: couldn't find remote ref",
                    )
                if args and args[0] == "checkout":
                    checked_out.append(args[2])
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            with (
                mock.patch.object(
                    upgrade_repair,
                    "_repair_files",
                    return_value=(dockerfile, None, {}, "", "binary"),
                ),
                mock.patch.object(upgrade_repair, "_git", side_effect=fake_git),
                mock.patch.object(
                    upgrade_repair, "session_dir", return_value=root / "session"
                ),
                mock.patch.object(
                    upgrade_repair.build_runner,
                    "activate_docker_shim",
                    return_value="",
                ),
                mock.patch.object(upgrade_repair.build_runner, "docker_rm"),
                mock.patch.object(
                    upgrade_repair.build_runner, "docker_rm_by_label"
                ),
                mock.patch.object(
                    upgrade_repair.build_runner, "docker_rm_images_by_label"
                ),
                mock.patch.object(upgrade_repair, "_emit_output") as emit,
                mock.patch.dict(
                    os.environ,
                    {
                        "GITCODE_TOKEN": "token",
                        "SOURCE_REPO_DIR": str(repo),
                        "OPENCODE_BIN": sys.executable,
                    },
                ),
            ):
                with self.assertRaises(SystemExit):
                    upgrade_repair.run(
                        task_spec_path=task_spec_in,
                        evidence_dirs=[],
                        instructions="",
                        task_spec_out=root / "out" / "task-spec.json",
                        mode="repair",
                    )

            self.assertEqual(
                fetched,
                [
                    "+refs/heads/auto/version-update/demo/1.2.3-oe2403sp4:"
                    "refs/remotes/upgrade/auto/version-update/demo/1.2.3-oe2403sp4",
                    "+refs/heads/auto/image-audit/demo/1.2.3:"
                    "refs/remotes/upgrade/auto/image-audit/demo/1.2.3",
                ],
            )
            self.assertEqual(
                checked_out, ["auto/image-audit/demo/1.2.3"]
            )


class NoChangeTaskSpecTest(unittest.TestCase):
    def test_no_change_exit_still_writes_task_spec(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = root / "repo"
            dockerfile = (
                "FROM openeuler/openeuler:24.03-lts-sp4\n"
                "# autopilot: refresh dnf metadata\n"
                "ARG VERSION=1.2.3\n"
            )
            version_dir = repo / "Database" / "demo" / "1.2.3" / "24.03-lts-sp4"
            version_dir.mkdir(parents=True)
            (version_dir / "Dockerfile").write_text(
                dockerfile, encoding="utf-8"
            )
            task_spec_in = root / "in" / "task-spec.json"
            task_spec_in.parent.mkdir()
            task_spec_in.write_text(
                json.dumps(
                    {
                        "app": "demo",
                        "version": "1.2.3",
                        "os_version": "24.03-lts-sp4",
                        "domain": "Database",
                        "source_url": "https://github.com/acme/demo",
                        "scenario": "version-update",
                    }
                ),
                encoding="utf-8",
            )
            task_spec_out = root / "out" / "task-spec.json"

            with (
                mock.patch.object(
                    upgrade_repair,
                    "_repair_files",
                    return_value=(dockerfile, None, {}, "", "binary"),
                ),
                mock.patch.object(
                    upgrade_repair,
                    "_git",
                    return_value=SimpleNamespace(
                        returncode=0, stdout="", stderr=""
                    ),
                ),
                mock.patch.object(
                    upgrade_repair, "session_dir", return_value=root / "session"
                ),
                mock.patch.object(
                    upgrade_repair.build_runner,
                    "activate_docker_shim",
                    return_value="",
                ),
                mock.patch.object(upgrade_repair.build_runner, "docker_rm"),
                mock.patch.object(
                    upgrade_repair.build_runner, "docker_rm_by_label"
                ),
                mock.patch.object(
                    upgrade_repair.build_runner, "docker_rm_images_by_label"
                ),
                mock.patch.object(upgrade_repair, "_emit_output"),
                mock.patch.dict(
                    os.environ,
                    {
                        "GITCODE_TOKEN": "token",
                        "SOURCE_REPO_DIR": str(repo),
                        "OPENCODE_BIN": sys.executable,
                    },
                ),
            ):
                with self.assertRaises(SystemExit):
                    upgrade_repair.run(
                        task_spec_path=task_spec_in,
                        evidence_dirs=[],
                        instructions="",
                        task_spec_out=task_spec_out,
                        mode="repair",
                    )

            self.assertTrue(task_spec_out.is_file())
            written = json.loads(task_spec_out.read_text(encoding="utf-8"))
            self.assertEqual(written["app"], "demo")
            self.assertEqual(written["version"], "1.2.3")
            self.assertEqual(written["os_version"], "24.03-lts-sp4")
            self.assertEqual(written["install_mode"], "binary")


if __name__ == "__main__":
    unittest.main()
