"""场景二 AI Dockerfile 生成单测（不联网、不调用真实 Agent）。"""

from __future__ import annotations

import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.harness import upgrade_apply  # noqa: E402
from scripts.lib import version_upgrade  # noqa: E402


def _make_executable(path: Path) -> Path:
    """Mark a generated test script executable.

    ``kunpeng.not_executable`` only fires on POSIX, so a test that forgets the
    executable bit passes on Windows and fails on the Linux runners.
    """
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path

_EVIDENCE = {
    "tag": "v2.17.0",
    "tag_url": "https://github.com/apache/kvrocks/releases/tag/v2.17.0",
    "commit_sha": "abc123",
    "collector": [
        {
            "check_id": "kp.l1.arm_ci",
            "result": "supported",
            "excerpt": "ARM 原生 job 全 success",
            "test_depth": "build_only",
        },
        {
            "check_id": "kp.l1.doc_declared",
            "result": "not_found",
        },
        {
            "check_id": "kp.l1.release_artifact",
            "result": "not_found",
        },
    ],
}


_COMPLIANT_BODY = """

EXPECTED_VERSION="${EXPECTED_VERSION:?EXPECTED_VERSION is required}"

test_binary_present() {
    if command -v myapp >/dev/null 2>&1; then
        echo "PASS: binary myapp exists"
        return 0
    fi
    echo "FAIL: binary myapp not found in PATH"
    return 1
}

test_version() {
    local out
    out="$(myapp --version 2>&1 || true)"
    if [ "${out}" = "myapp version ${EXPECTED_VERSION}" ]; then
        echo "PASS: exact version ${out}"
        return 0
    fi
    echo "FAIL: expected 'myapp version ${EXPECTED_VERSION}', got '${out}'"
    return 1
}

main() {
    local failures=0
    test_binary_present || failures=$((failures + 1))
    test_version        || failures=$((failures + 1))
    if [ "${failures}" -eq 0 ]; then
        echo "ALL_TESTS_PASSED"
        return 0
    fi
    echo "TESTS_FAILED: ${failures} failure(s)"
    return 1
}

main "$@"
"""

_SCRIPT_WITH_MKTEMP_WITHOUT_TRAP = """#!/bin/bash
set -euo pipefail

EXPECTED_VERSION="${EXPECTED_VERSION:?EXPECTED_VERSION is required}"

test_version() {
    local out work
    out="$(myapp --version 2>&1 || true)"
    work="$(mktemp -d)"
    if [ "${out}" = "myapp version ${EXPECTED_VERSION}" ]; then
        echo "PASS: exact version ${out}"
        return 0
    fi
    echo "FAIL: expected 'myapp version ${EXPECTED_VERSION}', got '${out}'"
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


def _make_app(root: Path) -> Path:
    app = root / "Database" / "kvrocks"
    image = app / "2.16.0" / "24.03-lts-sp4"
    image.mkdir(parents=True)
    (image / "Dockerfile").write_text(
        "FROM openeuler/openeuler:24.03-lts-sp4\n"
        "ARG VERSION=2.16.0\n"
        "RUN curl -o /tmp/kvrocks.tar.gz https://example.com/kvrocks-2.16.0.tar.gz\n",
        encoding="utf-8",
    )
    return app


class DockerfilePromptTest(unittest.TestCase):
    def test_prompt_carries_contract_old_file_and_dashboard_evidence(self) -> None:
        app = Path("/tmp/Database/kvrocks")
        plan = version_upgrade.UpgradePlan(
            old_version="2.16.0",
            os_version="24.03-lts-sp4",
            src_dir=app / "2.16.0" / "24.03-lts-sp4",
        )
        prompt = upgrade_apply.build_dockerfile_prompt(
            app="kvrocks",
            domain="Database",
            plan=plan,
            item={
                "version": "2.17.0",
                "source_url": "https://github.com/apache/kvrocks",
                "evidence": _EVIDENCE,
            },
            old_dockerfile="FROM openeuler/openeuler:24.03-lts-sp4\nARG VERSION=2.16.0\n",
        )

        self.assertIn("Immutable task contract", prompt)
        self.assertIn('"new_version": "2.17.0"', prompt)
        self.assertIn("ARG VERSION=2.16.0", prompt)
        self.assertIn("kp.l1.arm_ci", prompt)
        self.assertIn("ARM 原生 job 全 success", prompt)
        self.assertIn("dockerfile", prompt)

    def test_prompt_marks_binary_install_and_skips_source_build(self) -> None:
        app = Path("/tmp/Database/kvrocks")
        plan = version_upgrade.UpgradePlan(
            old_version="2.16.0",
            os_version="24.03-lts-sp4",
            src_dir=app / "2.16.0" / "24.03-lts-sp4",
        )
        prompt = upgrade_apply.build_dockerfile_prompt(
            app="kvrocks",
            domain="Database",
            plan=plan,
            item={
                "version": "2.17.0",
                "source_url": "https://github.com/apache/kvrocks",
                "evidence": {
                    **_EVIDENCE,
                    "install_candidates": [
                        {
                            "type": "binary",
                            "url": "https://example.com/kvrocks-2.17.0.tar.gz",
                            "artifact": "kvrocks-2.17.0.tar.gz",
                        }
                    ],
                },
            },
            old_dockerfile="FROM openeuler/openeuler:24.03-lts-sp4\n",
        )

        self.assertIn("Install candidates (reference for the Dockerfile)", prompt)
        self.assertIn("候选安装方式", prompt)
        self.assertIn("若最终采用 binary", prompt)
        self.assertIn("install_mode", prompt)
        self.assertIn("aarch64_patch", prompt)
        self.assertIn("aarch64.patch", prompt)
        self.assertIn("https://example.com/kvrocks-2.17.0.tar.gz", prompt)

    def test_prompt_carries_manifest_build_notes(self) -> None:
        app = Path("/tmp/Storage/drbd")
        plan = version_upgrade.UpgradePlan(
            old_version="9.31.0",
            os_version="24.03-lts-sp4",
            src_dir=app / "9.31.0" / "24.03-lts-sp4",
        )
        prompt = upgrade_apply.build_dockerfile_prompt(
            app="drbd",
            domain="Storage",
            plan=plan,
            item={
                "version": "9.3.5",
                "source_url": "https://github.com/LINBIT/drbd",
                "build_notes": "build the kernel module",
            },
            old_dockerfile="FROM openeuler/openeuler:24.03-lts-sp4\n",
        )
        self.assertIn('"build_notes": "build the kernel module"', prompt)

    def test_prompt_carries_the_app_notes_document(self) -> None:
        from scripts.lib import app_notes

        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "kvrocks.md").write_text(
                "---\napp: kvrocks\n---\n# kvrocks\n\n先确认下载 URL。\n",
                encoding="utf-8",
            )
            with mock.patch.object(app_notes, "_notes_dir", return_value=Path(tmp)):
                notes = app_notes.load("kvrocks")
        prompt = upgrade_apply.build_dockerfile_prompt(
            app="kvrocks",
            domain="Database",
            plan=version_upgrade.UpgradePlan(
                old_version="2.16.0",
                os_version="24.03-lts-sp4",
                src_dir=Path("/tmp/Database/kvrocks/2.16.0/24.03-lts-sp4"),
            ),
            item={"version": "2.17.0", "source_url": "https://example.com"},
            old_dockerfile="FROM openeuler/openeuler:24.03-lts-sp4\n",
            notes=notes,
        )

        self.assertIn("## App upgrade notes", prompt)
        self.assertIn("先确认下载 URL", prompt)

    def test_replay_section_targets_the_second_architecture(self) -> None:
        section = upgrade_apply.container_verification_section(
            staging=Path("/tmp/context"),
            container="oe-upgrade-demo-replay",
            output_dockerfile=Path("/tmp/final-Dockerfile"),
            build_log=Path("/tmp/build-log.md"),
            arch="aarch64",
            mode="replay",
        )

        self.assertIn("aarch64", section)
        self.assertIn("x86_64 的容器里逐条重放通过", section)
        self.assertIn("只修复与架构相关的问题", section)
        self.assertIn("docker exec", section)


class GenerateDockerfileTest(unittest.TestCase):
    def test_agent_gets_the_evidence_and_its_output_is_used(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _make_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            item = {
                "version": "2.17.0",
                "source_url": "https://github.com/apache/kvrocks",
                "evidence": _EVIDENCE,
            }
            captured: dict = {}
            patch = (
                "diff --git a/src/main.c b/src/main.c\n"
                "--- a/src/main.c\n"
                "+++ b/src/main.c\n"
                "@@ -1 +1 @@\n"
                "-#error x86 only\n"
                "+int main(void) { return 0; }\n"
            )

            def fake_run_agent(**kwargs):
                captured.update(kwargs)
                return SimpleNamespace(
                    payload={
                        "success": True,
                        "dockerfile": (
                            "FROM openeuler/openeuler:24.03-lts-sp4\n"
                            "ARG VERSION=2.17.0\n"
                            "COPY aarch64.patch /tmp/aarch64.patch\n"
                            "RUN patch -p1 < /tmp/aarch64.patch\n"
                        ),
                        "aarch64_patch": patch,
                        "summary": "bump version and download URL",
                        "app_note": "构建约 40 分钟；必须保留 boost 依赖。",
                    }
                )

            with (
                mock.patch.object(upgrade_apply, "run_agent", fake_run_agent),
                mock.patch.object(upgrade_apply, "_reset_workspace"),
                mock.patch.object(upgrade_apply.ai_provider, "api_key", return_value="k"),
                mock.patch.object(
                    upgrade_apply.shutil, "which", return_value="/usr/bin/opencode"
                ),
                mock.patch.object(
                    upgrade_apply.build_runner, "activate_docker_shim", return_value=""
                ),
                mock.patch.object(upgrade_apply.build_runner, "docker_rm"),
                mock.patch.object(upgrade_apply.build_runner, "docker_rm_by_label"),
                mock.patch.object(
                    upgrade_apply.build_runner, "docker_rm_images_by_label"
                ),
            ):
                dockerfile, supporting, app_note, install_mode, aarch64_patch = (
                    upgrade_apply._generate_dockerfile(
                        repo_dir=app.parent.parent,
                        app="kvrocks",
                        domain="Database",
                        plan=plan,
                        item=item,
                    )
                )

        self.assertEqual(supporting, {})
        self.assertEqual(app_note, "构建约 40 分钟；必须保留 boost 依赖。")
        self.assertEqual(install_mode, "source")
        self.assertEqual(aarch64_patch, patch.rstrip())
        self.assertEqual(captured["role"], "upgrade_creator")
        self.assertIn("kp.l1.release_artifact", captured["prompt"])
        self.assertIn("Container build verification", captured["prompt"])
        self.assertIn("docker exec", captured["prompt"])
        self.assertIn("ARG VERSION=2.17.0", dockerfile)

    def test_agent_must_audit_every_supporting_script(self) -> None:
        """Dockerfile 引用的辅助脚本少了审计结论就判失败，不允许静默沿用旧脚本。"""
        with tempfile.TemporaryDirectory() as tmp:
            app = _make_app(Path(tmp))
            src = app / "2.16.0" / "24.03-lts-sp4"
            (src / "build.sh").write_text("#!/bin/bash\nmake\n", encoding="utf-8")
            (src / "Dockerfile").write_text(
                "FROM openeuler/openeuler:24.03-lts-sp4\n"
                "ARG VERSION=2.16.0\n"
                "COPY build.sh /opt/\n",
                encoding="utf-8",
            )
            plan = version_upgrade.plan_upgrade(app)
            item = {"version": "2.17.0", "source_url": "https://example.com"}
            prompts: list[str] = []

            def fake_run_agent(**kwargs):
                prompts.append(kwargs["prompt"])
                return SimpleNamespace(
                    payload={
                        "success": True,
                        "dockerfile": (
                            "FROM openeuler/openeuler:24.03-lts-sp4\n"
                            "ARG VERSION=2.17.0\n"
                            "COPY build.sh /opt/\n"
                        ),
                        "summary": "bump",
                    }
                )

            with (
                mock.patch.object(upgrade_apply, "run_agent", fake_run_agent),
                mock.patch.object(upgrade_apply, "_reset_workspace"),
                mock.patch.object(upgrade_apply.ai_provider, "api_key", return_value="k"),
                mock.patch.object(
                    upgrade_apply.shutil, "which", return_value="/usr/bin/opencode"
                ),
                mock.patch.object(
                    upgrade_apply.build_runner, "activate_docker_shim", return_value=""
                ),
                mock.patch.object(upgrade_apply.build_runner, "docker_rm"),
                mock.patch.object(upgrade_apply.build_runner, "docker_rm_by_label"),
                mock.patch.object(
                    upgrade_apply.build_runner, "docker_rm_images_by_label"
                ),
            ):
                with self.assertRaises(version_upgrade.UpgradeError):
                    upgrade_apply._generate_dockerfile(
                        repo_dir=app.parent.parent,
                        app="kvrocks",
                        domain="Database",
                        plan=plan,
                        item=item,
                    )

        self.assertIn("Supporting build scripts (mandatory audit)", prompts[0])
        self.assertIn("build.sh", prompts[0])

    def test_dockerfile_written_by_agent_survives_a_timeout(self) -> None:
        """Agent 超时不等于零产出：容器里落盘的 Dockerfile 优先于退出码。"""
        with tempfile.TemporaryDirectory() as tmp:
            app = _make_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            item = {"version": "2.17.0", "source_url": "https://example.com"}
            fixed = (
                "FROM openeuler/openeuler:24.03-lts-sp4\n"
                "ARG VERSION=2.17.0\n"
            )
            session_root = Path(tmp) / "session"

            def fake_session_dir(*args, **kwargs):
                session_root.mkdir(parents=True, exist_ok=True)
                return session_root

            def fake_run_agent(**kwargs):
                (session_root / "final-Dockerfile").write_text(
                    fixed, encoding="utf-8"
                )
                raise TimeoutError("agent budget exhausted")

            with (
                mock.patch.object(upgrade_apply, "run_agent", fake_run_agent),
                mock.patch.object(upgrade_apply, "session_dir", fake_session_dir),
                mock.patch.object(upgrade_apply, "_reset_workspace"),
                mock.patch.object(upgrade_apply.ai_provider, "api_key", return_value="k"),
                mock.patch.object(
                    upgrade_apply.shutil, "which", return_value="/usr/bin/opencode"
                ),
                mock.patch.object(
                    upgrade_apply.build_runner, "activate_docker_shim", return_value=""
                ),
                mock.patch.object(upgrade_apply.build_runner, "docker_rm"),
                mock.patch.object(upgrade_apply.build_runner, "docker_rm_by_label"),
                mock.patch.object(
                    upgrade_apply.build_runner, "docker_rm_images_by_label"
                ),
            ):
                dockerfile, _, app_note, _, _ = upgrade_apply._generate_dockerfile(
                    repo_dir=app.parent.parent,
                    app="kvrocks",
                    domain="Database",
                    plan=plan,
                    item=item,
                )

        self.assertEqual(dockerfile.strip(), fixed.strip())
        self.assertEqual(app_note, "")


class EnsureTestScriptTest(unittest.TestCase):
    def test_missing_test_script_fails_fast_without_credentials(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _make_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            with (
                mock.patch.object(upgrade_apply.ai_provider, "api_key", return_value=""),
                mock.patch.dict(upgrade_apply.os.environ, {"OPENCODE_BIN": ""}),
                mock.patch.object(upgrade_apply.shutil, "which", return_value=None),
            ):
                with self.assertRaises(version_upgrade.UpgradeError):
                    upgrade_apply._ensure_test_script(
                        repo_dir=app.parent.parent,
                        app="kvrocks",
                        domain="Database",
                        plan=plan,
                        item={"version": "2.17.0"},
                        dockerfile_text="",
                    )

    def test_missing_test_script_is_generated_by_creator_qa_chain(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _make_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            captured: dict = {}
            dockerfile_text = (
                "FROM openeuler/openeuler:24.03-lts-sp4\n"
                "ARG VERSION=2.17.0\n"
            )

            def fake_generate(**kwargs):
                captured.update(kwargs)
                test_path = app / "tests" / "test.sh"
                test_path.parent.mkdir(parents=True, exist_ok=True)
                test_path.write_text(_COMPLIANT_BODY, encoding="utf-8")
                return []

            with (
                mock.patch.object(
                    upgrade_apply.ai_provider, "api_key", return_value="k"
                ),
                mock.patch.object(
                    upgrade_apply.shutil, "which", return_value="/usr/bin/opencode"
                ),
                mock.patch.object(
                    upgrade_apply,
                    "_git",
                    return_value=SimpleNamespace(stdout="deadbeef\n"),
                ),
                mock.patch.object(
                    upgrade_apply.docker_testcase,
                    "generate_docker_test_script",
                    side_effect=fake_generate,
                ),
            ):
                status = upgrade_apply._ensure_test_script(
                    repo_dir=app.parent.parent,
                    app="kvrocks",
                    domain="Database",
                    plan=plan,
                    item={
                        "version": "2.17.0",
                        "source_url": "https://github.com/apache/kvrocks",
                    },
                    dockerfile_text=dockerfile_text,
                )

        self.assertEqual(status, "added")
        self.assertEqual(captured["task"].version, "2.16.0")
        self.assertEqual(captured["task"].os_version, "24.03-lts-sp4")
        self.assertEqual(captured["task"].scenario, "version-update")
        self.assertEqual(captured["base_sha"], "deadbeef")
        self.assertEqual(captured["timeout"], 5400)
        self.assertIn("2.17.0", captured["extra_context"])
        self.assertIn("ARG VERSION=2.17.0", captured["extra_context"])

    def test_existing_script_without_assertion_fails_fast(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _make_app(Path(tmp))
            tests_dir = app / "tests"
            tests_dir.mkdir()
            (tests_dir / "test.sh").write_text(
                "#!/bin/bash\n"
                ': "${EXPECTED_VERSION:?EXPECTED_VERSION is required}"\n'
                "test_nothing() {\n"
                '    echo "PASS: nothing was checked"\n'
                "}\n"
                "test_nothing\n",
                encoding="utf-8",
            )
            _make_executable(tests_dir / "test.sh")
            plan = version_upgrade.plan_upgrade(app)
            with self.assertRaises(version_upgrade.UpgradeError):
                upgrade_apply._ensure_test_script(
                    repo_dir=app.parent.parent,
                    app="kvrocks",
                    domain="Database",
                    plan=plan,
                    item={"version": "2.17.0"},
                    dockerfile_text="",
                )

    def test_existing_script_with_set_e_is_repaired(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _make_app(Path(tmp))
            tests_dir = app / "tests"
            tests_dir.mkdir()
            script = tests_dir / "test.sh"
            script.write_text(
                "#!/bin/bash\nset -euo pipefail\n" + _COMPLIANT_BODY,
                encoding="utf-8",
                newline="\n",
            )
            _make_executable(script)
            plan = version_upgrade.plan_upgrade(app)

            status = upgrade_apply._ensure_test_script(
                repo_dir=app.parent.parent,
                app="kvrocks",
                domain="Database",
                plan=plan,
                item={"version": "2.17.0"},
                dockerfile_text="",
            )

            self.assertEqual(status, "existing-fixed")
            text = script.read_text(encoding="utf-8")
            self.assertIn("set -uo pipefail", text)
            self.assertNotIn("set -euo pipefail", text)

    def test_set_e_and_mktemp_without_trap_are_repaired(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _make_app(Path(tmp))
            tests_dir = app / "tests"
            tests_dir.mkdir()
            script = tests_dir / "test.sh"
            script.write_text(
                _SCRIPT_WITH_MKTEMP_WITHOUT_TRAP,
                encoding="utf-8",
                newline="\n",
            )
            _make_executable(script)
            plan = version_upgrade.plan_upgrade(app)

            status = upgrade_apply._ensure_test_script(
                repo_dir=app.parent.parent,
                app="kvrocks",
                domain="Database",
                plan=plan,
                item={"version": "2.17.0"},
                dockerfile_text="",
            )

            self.assertEqual(status, "existing-fixed")
            text = script.read_text(encoding="utf-8")
            self.assertIn("set -uo pipefail", text)
            self.assertIn("""trap 'rm -rf "${work}"' EXIT""", text)

    def test_set_e_repair_keeps_file_when_other_violations_remain(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _make_app(Path(tmp))
            tests_dir = app / "tests"
            tests_dir.mkdir()
            script = tests_dir / "test.sh"
            original = (
                "#!/bin/bash\nset -euo pipefail\n" + _COMPLIANT_BODY + "\nexit 0\n"
            )
            script.write_text(original, encoding="utf-8", newline="\n")
            _make_executable(script)
            plan = version_upgrade.plan_upgrade(app)

            with self.assertRaises(version_upgrade.UpgradeError):
                upgrade_apply._ensure_test_script(
                    repo_dir=app.parent.parent,
                    app="kvrocks",
                    domain="Database",
                    plan=plan,
                    item={"version": "2.17.0"},
                    dockerfile_text="",
                )

            self.assertEqual(script.read_text(encoding="utf-8"), original)


class UpgradePrTitleTest(unittest.TestCase):
    def test_title_prefers_the_agent_install_mode(self) -> None:
        from scripts.harness import upgrade_open_pr

        binary = upgrade_open_pr.build_title(
            {
                "app": "grpc",
                "version": "1.85.4",
                "os_version": "24.03-lts-sp4",
                "install_mode": "binary",
                "evidence": {"install_candidates": [{"type": "source"}]},
            }
        )
        source = upgrade_open_pr.build_title(
            {
                "app": "grpc",
                "version": "1.85.4",
                "os_version": "24.03-lts-sp4",
                "install_mode": "source",
                "evidence": {
                    "install_candidates": [
                        {"type": "binary", "url": "https://example.com/bin"}
                    ]
                },
            }
        )

        self.assertEqual(
            binary,
            "【自动升级】[kunpeng-install:binary] upgrade grpc 1.85.4 "
            "on openEuler 24.03-lts-sp4",
        )
        self.assertEqual(
            source,
            "【自动升级】[kunpeng-install:source] upgrade grpc 1.85.4 "
            "on openEuler 24.03-lts-sp4",
        )

    def test_title_falls_back_to_candidates_without_agent_mode(self) -> None:
        from scripts.harness import upgrade_open_pr

        title = upgrade_open_pr.build_title(
            {
                "app": "grpc",
                "version": "1.85.4",
                "os_version": "24.03-lts-sp4",
                "evidence": {
                    "install_candidates": [
                        {"type": "binary", "url": "https://example.com/bin"}
                    ]
                },
            }
        )

        self.assertEqual(
            title,
            "【自动升级】[kunpeng-install:binary] upgrade grpc 1.85.4 "
            "on openEuler 24.03-lts-sp4",
        )


class UpgradePrBodyTest(unittest.TestCase):
    def _item(self) -> dict:
        return {
            "app": "grpc",
            "version": "1.85.4",
            "domain": "rpc",
            "os_version": "24.03-LTS-SP4",
            "evidence": {
                "source": "gitcode-issue",
                "repo_url": "https://github.com/grpc/grpc",
                "version": "1.85.4",
                "support_level": "L1",
                "collector": [
                    {"check_id": "kp.l1.arm_ci", "result": "supported"}
                ],
            },
        }

    def test_body_omits_upstream_evidence_and_links_the_run(self) -> None:
        from scripts.harness import upgrade_open_pr

        run_url = "https://github.com/example/autopilot/actions/runs/1"
        body = upgrade_open_pr.build_body(
            self._item(), "existing", run_url=run_url
        )

        self.assertNotIn("## 上游证据", body)
        self.assertNotIn("Issue 提供的上游证据", body)
        self.assertNotIn("L3 openEuler", body)
        self.assertNotIn("kp.l1.arm_ci", body)
        self.assertNotIn("本 PR 由场景二（应用自动升级）生成", body)
        self.assertIn("双架构原生构建 + 功能测试已在自托管 Runner 上通过", body)
        self.assertIn("流水线运行记录", body)
        self.assertIn(run_url, body)
        # 统一表格版式
        self.assertIn("## 概览", body)
        self.assertIn("| 场景 | ② 应用自动升级 |", body)
        self.assertIn("## 变更", body)
        self.assertIn("| 检查项 | 结果 |", body)

    def test_body_without_run_url_has_no_run_link(self) -> None:
        from scripts.harness import upgrade_open_pr

        body = upgrade_open_pr.build_body(self._item(), "existing")

        self.assertNotIn("## 上游证据", body)
        self.assertNotIn("流水线运行记录", body)

    def test_body_hides_internal_test_contract_rule_numbers(self) -> None:
        from scripts.harness import upgrade_open_pr

        for status in ("existing-fixed", "existing-repaired"):
            body = upgrade_open_pr.build_body(self._item(), status)

            self.assertNotIn("KunpengTest", body)
            self.assertNotIn("4.7", body)
            self.assertIn("本次", body)

    def test_body_lists_all_actual_changed_files(self) -> None:
        from scripts.harness import upgrade_open_pr

        item = self._item()
        item["changed_files"] = [
            {"status": "A", "path": "rpc/grpc/1.85.4/24.03-LTS-SP4/Dockerfile"},
            {"status": "M", "path": "rpc/grpc/doc/image-info.yml"},
            {"status": "M", "path": "rpc/grpc/meta.yml"},
            {"status": "M", "path": "rpc/grpc/README.md"},
            {"status": "A", "path": "rpc/grpc/tests/test.sh"},
        ]
        body = upgrade_open_pr.build_body(item, "added")

        for path in (
            "rpc/grpc/1.85.4/24.03-LTS-SP4/Dockerfile",
            "rpc/grpc/doc/image-info.yml",
            "rpc/grpc/meta.yml",
            "rpc/grpc/README.md",
            "rpc/grpc/tests/test.sh",
        ):
            self.assertIn(f"`{path}`", body)
        self.assertIn("追加 `1.85.4` 版本行", body)
        self.assertIn("新增功能测试脚本（AI 生成 + 静态校验通过）", body)
        change_section = body.split("## 变更", 1)[1].split("## 验证", 1)[0]
        self.assertEqual(change_section.count("| `rpc/grpc/"), 5)

    def test_open_pr_recomputes_changes_from_final_branch(self) -> None:
        import json
        import os
        import subprocess
        from scripts.harness import upgrade_open_pr

        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()

            def run(*args: str) -> None:
                subprocess.run(
                    ["git", "-C", str(repo), *args],
                    check=True,
                    capture_output=True,
                    text=True,
                )

            run("init", "-b", "master")
            run("config", "user.email", "test@example.com")
            run("config", "user.name", "Test")
            app = repo / "AI" / "graphiti"
            (app / "tests").mkdir(parents=True)
            (app / "tests" / "test.sh").write_text("old\n", encoding="utf-8")
            (app / "meta.yml").write_text("old\n", encoding="utf-8")
            run("add", ".")
            run("commit", "-m", "base")
            run("update-ref", "refs/remotes/origin/master", "HEAD")
            (app / "tests" / "test.sh").write_text("new\n", encoding="utf-8")
            (app / "meta.yml").write_text("new\n", encoding="utf-8")
            (app / "2.0.0").mkdir()
            (app / "2.0.0" / "Dockerfile").write_text("FROM scratch\n", encoding="utf-8")
            run("add", ".")
            run("commit", "-m", "upgrade")

            captured = {}

            def fake_create(*args, **kwargs):
                captured["body"] = args[4]
                return {"web_url": "https://gitcode.com/pr/1"}

            item = self._item()
            item.update(
                {
                    "app": "graphiti",
                    "domain": "AI",
                    "version": "2.0.0",
                    "os_version": "24.03-lts-sp4",
                    "test_status": "existing",
                    "changed_files": [
                        {
                            "status": "A",
                            "path": "AI/graphiti/2.0.0/24.03-lts-sp4/Dockerfile",
                        },
                        {"status": "M", "path": "AI/graphiti/meta.yml"},
                    ],
                }
            )
            with mock.patch.object(
                upgrade_open_pr, "create_pull_request", fake_create
            ), mock.patch.object(
                sys,
                "argv",
                [
                    "upgrade_open_pr.py",
                    "--item",
                    json.dumps(item),
                    "--branch",
                    "auto/version-update/graphiti/2.0.0-oe2403sp4",
                    "--repo-dir",
                    str(repo),
                    "--test-status",
                    "existing",
                ],
            ), mock.patch.dict(os.environ, {"GITCODE_TOKEN": "token"}):
                self.assertEqual(upgrade_open_pr.main(), 0)

        body = captured["body"]
        change_section = body.split("## 变更", 1)[1].split("## 验证", 1)[0]
        self.assertIn("`AI/graphiti/tests/test.sh`", change_section)
        self.assertIn("`AI/graphiti/2.0.0/Dockerfile`", change_section)
        self.assertIn("`AI/graphiti/meta.yml`", change_section)
        self.assertEqual(change_section.count("| `AI/graphiti/"), 3)
        self.assertNotIn("本次未改动", body)
        self.assertIn("本次修复该脚本后复用原有测试", body)


def test_branch_changes_reads_real_diff() -> None:
    import subprocess

    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()

        def run(*args: str) -> None:
            subprocess.run(
                ["git", "-C", str(repo), *args],
                check=True,
                capture_output=True,
                text=True,
            )

        run("init", "-b", "master")
        run("config", "user.email", "test@example.com")
        run("config", "user.name", "Test")
        (repo / "meta.yml").write_text("old\n", encoding="utf-8")
        (repo / "README.md").write_text("old\n", encoding="utf-8")
        run("add", ".")
        run("commit", "-m", "base")
        run("update-ref", "refs/remotes/origin/master", "HEAD")
        (repo / "meta.yml").write_text("new\n", encoding="utf-8")
        (repo / "README.md").write_text("new\n", encoding="utf-8")
        (repo / "test.sh").write_text("#!/bin/bash\n", encoding="utf-8")
        run("add", ".")
        run("commit", "-m", "upgrade")

        changes = upgrade_apply._branch_changes(repo, "master")

    assert changes == [
        {"status": "M", "path": "README.md"},
        {"status": "M", "path": "meta.yml"},
        {"status": "A", "path": "test.sh"},
    ]


if __name__ == "__main__":
    unittest.main()
