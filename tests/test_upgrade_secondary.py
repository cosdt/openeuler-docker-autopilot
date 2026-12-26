"""其他 supported openEuler 版本 Dockerfile 生成辅助逻辑单测。"""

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

from scripts.harness import upgrade_open_pr, upgrade_secondary  # noqa: E402
from scripts.lib import version_upgrade  # noqa: E402


def _make_app(root: Path) -> Path:
    app = root / "Database" / "redis"
    for version, os_version in (
        ("2.1.0", "24.03-lts-sp4"),
        ("2.0.0", "22.03-lts-sp4"),
    ):
        target = app / version / os_version
        target.mkdir(parents=True)
        (target / "Dockerfile").write_text(
            f"FROM openeuler/openeuler:{os_version}\n"
            f"ARG VERSION={version}\n"
            f"RUN echo redis-{version}\n",
            encoding="utf-8",
        )
    (app / "meta.yml").write_text(
        "2.1.0-oe2403sp4:\n"
        "  path: 2.1.0/24.03-lts-sp4/Dockerfile\n"
        "2.0.0-oe2203sp4:\n"
        "  path: 2.0.0/22.03-lts-sp4/Dockerfile\n",
        encoding="utf-8",
    )
    return app


class OtherOsPlanTest(unittest.TestCase):
    def test_prefers_same_os_source_even_if_other_os_is_newer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _make_app(Path(tmp))
            plan = version_upgrade.plan_upgrade_for_os(
                app, "2.2.0", "22.03-lts-sp4"
            )
            self.assertEqual(plan.old_version, "2.0.0")
            self.assertEqual(plan.os_version, "22.03-lts-sp4")
            self.assertEqual(plan.src_dir.name, "22.03-lts-sp4")

    def test_falls_back_to_any_os_source_when_target_os_has_no_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _make_app(Path(tmp))
            plan = version_upgrade.plan_upgrade_for_os(
                app, "2.2.0", "24.03-lts-sp3"
            )
            self.assertEqual(plan.old_version, "2.1.0")
            self.assertEqual(plan.os_version, "24.03-lts-sp3")
            self.assertEqual(plan.src_dir.name, "24.03-lts-sp4")

    def test_apply_can_add_new_os_for_already_published_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "Database" / "redis"
            source = app / "2.2.0" / "24.03-lts-sp4"
            source.mkdir(parents=True)
            (source / "Dockerfile").write_text(
                "FROM openeuler/openeuler:24.03-lts-sp4\nARG VERSION=2.2.0\n",
                encoding="utf-8",
            )
            (app / "meta.yml").write_text(
                "2.2.0-oe2403sp4:\n  path: 2.2.0/24.03-lts-sp4/Dockerfile\n",
                encoding="utf-8",
            )
            plan = version_upgrade.plan_upgrade_for_os(
                app, "2.2.0", "22.03-lts-sp4"
            )
            version_upgrade.apply_upgrade(
                app,
                plan,
                "2.2.0",
                "FROM openeuler/openeuler:22.03-lts-sp4\nARG VERSION=2.2.0\n",
            )
            self.assertTrue(
                (app / "2.2.0" / "22.03-lts-sp4" / "Dockerfile").is_file()
            )
            meta = (app / "meta.yml").read_text(encoding="utf-8")
            self.assertIn("2.2.0-oe2203sp4", meta)


class SecondaryPromptTest(unittest.TestCase):
    def test_prompt_mentions_target_version_and_reference_dockerfile(self) -> None:
        app = Path("/tmp/Database/redis")
        plan = version_upgrade.UpgradePlan(
            old_version="2.1.0",
            os_version="22.03-lts-sp4",
            src_dir=app / "2.1.0" / "24.03-lts-sp4",
        )
        prompt = upgrade_secondary.build_secondary_prompt(
            app="redis",
            domain="Database",
            version="2.2.0",
            target_os="22.03-lts-sp4",
            primary_os="24.03-lts-sp4",
            primary_dockerfile="FROM openeuler/openeuler:24.03-lts-sp4\n",
            plan=plan,
            old_dockerfile="FROM openeuler/openeuler:24.03-lts-sp4\n",
            item={
                "version": "2.2.0",
                "source_url": "https://example.com/redis",
                "evidence": {},
            },
        )
        self.assertIn("openEuler `22.03-lts-sp4`", prompt)
        self.assertIn("已验证的 openEuler `24.03-lts-sp4` Dockerfile", prompt)
        self.assertIn("## Final response contract", prompt)
        self.assertLess(
            prompt.index("已验证的 openEuler `24.03-lts-sp4` Dockerfile"),
            prompt.index("## Final response contract"),
        )


class GenerateDockerfileTest(unittest.TestCase):
    def test_generate_for_os_uses_agent_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = _make_app(root)
            plan = version_upgrade.plan_upgrade_for_os(
                app, "2.2.0", "22.03-lts-sp4"
            )
            payload = {
                "success": True,
                "dockerfile": (
                    "FROM openeuler/openeuler:22.03-lts-sp4\n"
                    "ARG VERSION=2.2.0\n"
                    "RUN echo redis-2.2.0\n"
                ),
                "aarch64_patch": None,
                "install_mode": "source",
                "summary": "ok",
                "app_note": None,
                "error": None,
            }
            with mock.patch.object(
                upgrade_secondary.ai_provider,
                "api_key",
                return_value="test-key",
            ), mock.patch.dict(
                os.environ, {"OPENCODE_BIN": "opencode"}
            ), mock.patch.object(
                upgrade_secondary,
                "run_agent",
                return_value=SimpleNamespace(payload=payload),
            ) as runner:
                dockerfile, updates, install_mode, patch = (
                    upgrade_secondary.generate_dockerfile_for_os(
                        repo_dir=root,
                        app="redis",
                        domain="Database",
                        version="2.2.0",
                        target_os="22.03-lts-sp4",
                        primary_os="24.03-lts-sp4",
                        primary_dockerfile=(
                            "FROM openeuler/openeuler:24.03-lts-sp4\n"
                        ),
                        plan=plan,
                        evidence={},
                        source_url="https://example.com/redis",
                    )
                )
            self.assertIn("22.03-lts-sp4", dockerfile)
            self.assertEqual(updates, {})
            self.assertEqual(install_mode, "source")
            self.assertEqual(patch, "")
            self.assertEqual(runner.call_count, 1)


class NoCloseIssueFlagTest(unittest.TestCase):
    def test_secondary_pr_creation_can_disable_closing_issue(self) -> None:
        captured = {}

        def fake_create(*args, **kwargs):
            captured.update(kwargs)
            captured["body"] = args[4]
            return {"web_url": "https://gitcode.com/pr/9"}

        item = {
            "app": "redis",
            "domain": "Database",
            "version": "2.2.0",
            "os_version": "22.03-lts-sp4",
            "source_url": "https://example.com/redis",
            "evidence": {},
            "install_mode": "source",
        }
        with mock.patch.object(upgrade_open_pr, "create_pull_request", fake_create):
            with mock.patch.object(
                sys,
                "argv",
                [
                    "upgrade_open_pr.py",
                    "--item",
                    json.dumps(item),
                    "--branch",
                    "auto/version-update/redis/2.2.0-oe2203sp4",
                    "--push-repo",
                    "bot/openeuler-docker-images",
                    "--issue-number",
                    "123",
                    "--no-close-related-issue",
                ],
            ), mock.patch.dict(os.environ, {"GITCODE_TOKEN": "token"}):
                self.assertEqual(upgrade_open_pr.main(), 0)
        self.assertIs(captured["close_related_issue"], False)
        self.assertNotIn("fixes #123", captured["body"])

    def test_default_pr_closes_issue_on_merge(self) -> None:
        captured = {}

        def fake_create(*args, **kwargs):
            captured.update(kwargs)
            captured["body"] = args[4]
            return {"web_url": "https://gitcode.com/pr/10"}

        item = {
            "app": "redis",
            "domain": "Database",
            "version": "2.2.0",
            "os_version": "22.03-lts-sp4",
            "source_url": "https://example.com/redis",
            "evidence": {},
            "install_mode": "source",
        }
        with mock.patch.object(upgrade_open_pr, "create_pull_request", fake_create):
            with mock.patch.object(
                sys,
                "argv",
                [
                    "upgrade_open_pr.py",
                    "--item",
                    json.dumps(item),
                    "--branch",
                    "auto/version-update/redis/2.2.0-oe2203sp4",
                    "--push-repo",
                    "bot/openeuler-docker-images",
                    "--issue-number",
                    "123",
                ],
            ), mock.patch.dict(os.environ, {"GITCODE_TOKEN": "token"}):
                self.assertEqual(upgrade_open_pr.main(), 0)
        self.assertIs(captured["close_related_issue"], True)
        self.assertIn("fixes #123", captured["body"])
