"""共享元数据追加式修改与 union 合并规则单测。"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.lib import version_upgrade  # noqa: E402


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    completed = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if completed.returncode != 0:
        raise AssertionError(
            f"git {' '.join(args)} failed: {completed.stderr or completed.stdout}"
        )
    return completed


class UnionAttributesTest(unittest.TestCase):
    def test_appends_missing_rules_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            attrs = root / ".gitattributes"
            attrs.write_text(
                "**/image-list.yml merge=union\n", encoding="utf-8"
            )
            changed = version_upgrade.ensure_union_merge_attributes(root)
            self.assertEqual(changed, attrs)
            text = attrs.read_text(encoding="utf-8")
            self.assertIn("**/image-list.yml merge=union", text)
            for rule in version_upgrade.UNION_MERGE_RULES:
                self.assertIn(rule, text)
            self.assertEqual(
                version_upgrade.ensure_union_merge_attributes(root), None
            )


class UnionMergeBehaviorTest(unittest.TestCase):
    def test_two_os_branches_append_shared_files_and_auto_merge(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _git(repo, "init", "-b", "master")
            _git(repo, "config", "user.email", "test@example.com")
            _git(repo, "config", "user.name", "Test")
            attrs = repo / ".gitattributes"
            attrs.write_text(
                "**/image-list.yml merge=union\n", encoding="utf-8"
            )
            app = repo / "AI" / "demo"
            doc = app / "doc"
            doc.mkdir(parents=True)
            (app / "README.md").write_text(
                "| Tag | Desc |\n|---|---|\n"
                "|[1.0-sp4](url1) | old sp4 |\n",
                encoding="utf-8",
            )
            (app / "doc" / "image-info.yml").write_text(
                "tags: |\n  |[1.0-sp4](url1) | old sp4 |\n",
                encoding="utf-8",
            )
            (app / "meta.yml").write_text(
                "1.0-sp4:\n  path: 1.0/24.03-lts-sp4/Dockerfile\n",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "base")
            _git(repo, "branch", "os-a")
            _git(repo, "branch", "os-b")

            for branch, os_version in (
                ("os-a", "24.03-lts-sp4"),
                ("os-b", "24.03-lts-sp3"),
            ):
                _git(repo, "checkout", branch)
                version_upgrade.ensure_union_merge_attributes(repo)
                with (app / "README.md").open("a", encoding="utf-8") as handle:
                    handle.write(
                        f"|[2.0-{os_version}](url) | new {os_version} |\n"
                    )
                with (app / "doc" / "image-info.yml").open(
                    "a", encoding="utf-8"
                ) as handle:
                    handle.write(
                        f"  |[2.0-{os_version}](url) | new {os_version} |\n"
                    )
                with (app / "meta.yml").open("a", encoding="utf-8") as handle:
                    handle.write(
                        f"2.0-{os_version}:\n"
                        f"  path: 2.0/{os_version}/Dockerfile\n"
                    )
                _git(repo, "add", ".")
                _git(repo, "commit", "-m", branch)

            _git(repo, "checkout", "master")
            _git(repo, "merge", "--no-edit", "os-a")
            merge = subprocess.run(
                ["git", "-C", str(repo), "merge", "--no-edit", "os-b"],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            self.assertEqual(merge.returncode, 0, merge.stdout + merge.stderr)
            readme = (app / "README.md").read_text(encoding="utf-8")
            meta = (app / "meta.yml").read_text(encoding="utf-8")
            info = (app / "doc" / "image-info.yml").read_text(encoding="utf-8")
            self.assertIn("2.0-24.03-lts-sp4", readme)
            self.assertIn("2.0-24.03-lts-sp3", readme)
            self.assertIn("2.0-24.03-lts-sp4", meta)
            self.assertIn("2.0-24.03-lts-sp3", meta)
            self.assertIn("2.0-24.03-lts-sp4", info)
            self.assertIn("2.0-24.03-lts-sp3", info)


class RegisterVersionForOsTest(unittest.TestCase):
    def test_adds_second_os_metadata_when_same_version_other_os_exists(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "AI" / "demo"
            for version, os_version in (
                ("1.0.0", "24.03-lts-sp4"),
                ("2.0.0", "24.03-lts-sp3"),
            ):
                target = app / version / os_version
                target.mkdir(parents=True)
                (target / "Dockerfile").write_text(
                    f"FROM openeuler/openeuler:{os_version}\n"
                    f"ARG VERSION={version}\n",
                    encoding="utf-8",
                )
            (app / "meta.yml").write_text(
                "1.0.0-oe2403sp4:\n  path: 1.0.0/24.03-lts-sp4/Dockerfile\n"
                "2.0.0-oe2403sp3:\n  path: 2.0.0/24.03-lts-sp3/Dockerfile\n",
                encoding="utf-8",
            )
            (app / "README.md").write_text(
                "| Tag | Description |\n|---|---|\n"
                "|[1.0.0-oe2403sp4](https://example/AI/demo/1.0.0/24.03-lts-sp4/Dockerfile) | demo 1.0.0 on openEuler 24.03-LTS-SP4 |\n"
                "|[2.0.0-oe2403sp3](https://example/AI/demo/2.0.0/24.03-lts-sp3/Dockerfile) | demo 2.0.0 on openEuler 24.03-LTS-SP3 |\n",
                encoding="utf-8",
            )
            info = app / "doc" / "image-info.yml"
            info.parent.mkdir(parents=True)
            info.write_text(
                "tags: |\n"
                "  |[1.0.0-oe2403sp4](https://example/AI/demo/1.0.0/24.03-lts-sp4/Dockerfile) | demo 1.0.0 on openEuler 24.03-LTS-SP4 |\n"
                "  |[2.0.0-oe2403sp3](https://example/AI/demo/2.0.0/24.03-lts-sp3/Dockerfile) | demo 2.0.0 on openEuler 24.03-LTS-SP3 |\n",
                encoding="utf-8",
            )
            target = app / "2.0.0" / "24.03-lts-sp4"
            target.mkdir(parents=True)
            (target / "Dockerfile").write_text(
                "FROM openeuler/openeuler:24.03-lts-sp4\nARG VERSION=2.0.0\n",
                encoding="utf-8",
            )
            version_upgrade.register_version_for_os(
                app, "2.0.0", "24.03-lts-sp4"
            )
            meta = (app / "meta.yml").read_text(encoding="utf-8")
            readme = (app / "README.md").read_text(encoding="utf-8")
            image_info = info.read_text(encoding="utf-8")
            self.assertIn("2.0.0-oe2403sp4", meta)
            self.assertIn("2.0.0/24.03-lts-sp4/Dockerfile", readme)
            self.assertIn("2.0.0/24.03-lts-sp3/Dockerfile", readme)
            self.assertIn("2.0.0/24.03-lts-sp4/Dockerfile", image_info)
            self.assertEqual(
                version_upgrade.register_version_for_os(
                    app, "2.0.0", "24.03-lts-sp4"
                ),
                [],
            )
