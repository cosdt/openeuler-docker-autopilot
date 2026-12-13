"""确定性应用版本升级单测。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.lib import version_upgrade  # noqa: E402


def _build_app(root: Path) -> Path:
    app = root / "Database" / "myapp"
    for version, os_version in (
        ("2.0.0", "24.03-lts-sp4"),
        ("2.1.0", "22.03-lts-sp3"),
    ):
        image = app / version / os_version
        image.mkdir(parents=True)
        (image / "Dockerfile").write_text(
            f"FROM openeuler/openeuler:24.03-lts-sp4\n"
            f"ARG VERSION={version}\n"
            f"RUN curl -o /tmp/x.tar.gz https://example.com/myapp-{version}.tar.gz\n",
            encoding="utf-8",
        )
    (app / "README.md").write_text(
        "# myapp\n\n"
        "```\n"
        "docker run myapp:2.1.0\n"
        "```\n"
        "\n"
        "| Tag | Currently | Architectures |\n"
        "|---|---|---|\n"
        "|[2.1.0-oe2203sp3](https://example.com/myapp/2.1.0/22.03-lts-sp3/Dockerfile)| myapp 2.1.0 on openEuler 22.03-LTS-SP3 | amd64, arm64 |\n",
        encoding="utf-8",
    )
    (app / "doc").mkdir()
    (app / "doc" / "image-info.yml").write_text(
        "tags: |\n"
        "  | Tag | Currently | Architectures |\n"
        "  |---|---|---|\n"
        "  |[2.1.0-oe2203sp3](https://example.com/myapp/2.1.0/22.03-lts-sp3/Dockerfile)| myapp 2.1.0 on openEuler 22.03-LTS-SP3 | amd64, arm64 |\n",
        encoding="utf-8",
    )
    (app / "meta.yml").write_text(
        "2.1.0-oe2203sp3:\n  path: 2.1.0/22.03-lts-sp3/Dockerfile\n", encoding="utf-8"
    )
    return app


def _new_dockerfile(version: str) -> str:
    return (
        "FROM openeuler/openeuler:24.03-lts-sp4\n"
        f"ARG VERSION={version}\n"
        f"RUN curl -o /tmp/x.tar.gz https://example.com/myapp-{version}.tar.gz\n"
    )


class PlanUpgradeTest(unittest.TestCase):
    def test_picks_highest_version_then_os(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            self.assertEqual(plan.old_version, "2.1.0")
            self.assertEqual(plan.os_version, "22.03-lts-sp3")

    def test_no_dockerfile_raises(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty = Path(tmp) / "Database" / "empty"
            empty.mkdir(parents=True)
            with pytest.raises(version_upgrade.UpgradeError):
                version_upgrade.plan_upgrade(empty)

    def test_prefers_the_same_version_line_below_the_target(self) -> None:
        """parquet 这类多版本线应用：1.18.2 不能复制版本更高的 2.12.0。"""
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "Bigdata" / "parquet"
            for version in ("1.18.1", "2.12.0"):
                directory = app / version / "24.03-lts-sp4"
                directory.mkdir(parents=True)
                (directory / "Dockerfile").write_text(
                    "FROM openeuler/openeuler:24.03-lts-sp4\n", encoding="utf-8"
                )

            plan = version_upgrade.plan_upgrade(app, target_version="1.18.2")

            self.assertEqual(plan.old_version, "1.18.1")
            self.assertEqual(plan.os_version, "24.03-lts-sp4")

    def test_target_newer_than_all_versions_keeps_highest_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "Bigdata" / "parquet"
            for version in ("1.18.1", "2.12.0"):
                directory = app / version / "24.03-lts-sp4"
                directory.mkdir(parents=True)
                (directory / "Dockerfile").write_text(
                    "FROM openeuler/openeuler:24.03-lts-sp4\n", encoding="utf-8"
                )

            plan = version_upgrade.plan_upgrade(app, target_version="3.0.0")

            self.assertEqual(plan.old_version, "2.12.0")

    def test_target_os_switches_destination_but_keeps_version_line(self) -> None:
        """containerd 这类有「目录名就是 OS」历史目录的应用，不能被它带偏。"""
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "Cloud" / "containerd"
            for version, os_version in (
                ("2.3.0", "24.03-lts-sp3"),
                ("24.03-lts-sp4", "24.03-lts-sp4"),
            ):
                directory = app / version / os_version
                directory.mkdir(parents=True)
                (directory / "Dockerfile").write_text(
                    f"FROM openeuler/openeuler:{os_version}\n", encoding="utf-8"
                )

            plan = version_upgrade.plan_upgrade(
                app, target_version="2.4.3", target_os="24.03-LTS-SP4"
            )

            self.assertEqual(plan.old_version, "2.3.0")
            self.assertEqual(plan.os_version, "24.03-lts-sp4")
            self.assertEqual(plan.src_dir.name, "24.03-lts-sp3")


class ApplyUpgradeTest(unittest.TestCase):
    def test_copies_tree_writes_generated_dockerfile_and_appends_meta(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            changed = version_upgrade.apply_upgrade(
                app, plan, "2.2.0", _new_dockerfile("2.2.0")
            )

            target = app / "2.2.0" / "22.03-lts-sp3"
            self.assertTrue((target / "Dockerfile").is_file())
            dockerfile = (target / "Dockerfile").read_text(encoding="utf-8")
            self.assertEqual(
                dockerfile,
                version_upgrade.ensure_repo_cache_cleaned(
                    _new_dockerfile("2.2.0")
                ),
            )

            # README / image-info 的版本表追加新行，旧行与正文保持不变
            readme = (app / "README.md").read_text(encoding="utf-8")
            self.assertIn("myapp 2.2.0 on openEuler 22.03-LTS-SP3", readme)
            self.assertIn("myapp 2.1.0 on openEuler 22.03-LTS-SP3", readme)
            self.assertIn("docker run myapp:2.1.0", readme)
            info = (app / "doc" / "image-info.yml").read_text(encoding="utf-8")
            self.assertIn("myapp 2.2.0 on openEuler 22.03-LTS-SP3", info)
            self.assertIn("myapp 2.1.0 on openEuler 22.03-LTS-SP3", info)

            meta = (app / "meta.yml").read_text(encoding="utf-8")
            self.assertIn("2.2.0-oe2203sp3:", meta)
            self.assertIn("path: 2.2.0/22.03-lts-sp3/Dockerfile", meta)
            # 旧条目保留
            self.assertIn("2.1.0-oe2203sp3:", meta)

            relative = {path.relative_to(app).as_posix() for path in changed}
            self.assertIn("2.2.0/22.03-lts-sp3/Dockerfile", relative)
            self.assertIn("README.md", relative)
            self.assertIn("doc/image-info.yml", relative)
            self.assertIn("meta.yml", relative)

    def test_target_os_rewrites_base_image_and_version_table_row(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(
                app, target_version="2.2.0", target_os="24.03-lts-sp4"
            )
            dockerfile = (
                "FROM openeuler/openeuler:22.03-lts-sp3\n"
                "ARG VERSION=2.2.0\n"
            )

            version_upgrade.apply_upgrade(app, plan, "2.2.0", dockerfile)

            target = app / "2.2.0" / "24.03-lts-sp4"
            text = (target / "Dockerfile").read_text(encoding="utf-8")
            self.assertIn("FROM openeuler/openeuler:24.03-lts-sp4", text)
            self.assertNotIn("22.03-lts-sp3", text)

            readme = (app / "README.md").read_text(encoding="utf-8")
            self.assertIn("[2.2.0-oe2403sp4]", readme)
            self.assertIn("myapp 2.2.0 on openEuler 24.03-LTS-SP4", readme)
            self.assertIn("2.2.0/24.03-lts-sp4/Dockerfile", readme)
            self.assertIn("myapp 2.1.0 on openEuler 22.03-LTS-SP3", readme)

            meta = (app / "meta.yml").read_text(encoding="utf-8")
            self.assertIn("2.2.0-oe2403sp4:", meta)
            self.assertIn("path: 2.2.0/24.03-lts-sp4/Dockerfile", meta)

    def test_writes_aarch64_patch_without_changing_other_patches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            (plan.src_dir / "other.patch").write_text("keep me\n", encoding="utf-8")
            dockerfile = _new_dockerfile("2.2.0") + (
                "COPY aarch64.patch /tmp/aarch64.patch\n"
                "RUN patch -p1 < /tmp/aarch64.patch\n"
            )
            patch = (
                "diff --git a/src/main.c b/src/main.c\n"
                "--- a/src/main.c\n"
                "+++ b/src/main.c\n"
                "@@ -1 +1 @@\n"
                "-#error x86 only\n"
                "+int main(void) { return 0; }\n"
            )

            changed = version_upgrade.apply_upgrade(
                app, plan, "2.2.0", dockerfile, aarch64_patch=patch
            )

            target = app / "2.2.0" / "22.03-lts-sp3"
            self.assertEqual((target / "aarch64.patch").read_text(), patch)
            self.assertEqual((target / "other.patch").read_text(), "keep me\n")
            self.assertIn(target / "aarch64.patch", changed)

    def test_rejects_invalid_aarch64_patch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            dockerfile = _new_dockerfile("2.2.0") + (
                "COPY aarch64.patch /tmp/aarch64.patch\n"
            )
            with pytest.raises(version_upgrade.UpgradeError, match="unified diff"):
                version_upgrade.apply_upgrade(
                    app, plan, "2.2.0", dockerfile, aarch64_patch="not a diff"
                )
            self.assertFalse((app / "2.2.0").exists())

    def test_appends_a_row_and_rewrites_underscore_tags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "Others" / "openjdk"
            image = app / "28.25" / "24.03-lts-sp4"
            image.mkdir(parents=True)
            (image / "Dockerfile").write_text(
                "FROM openeuler/openeuler:24.03-lts-sp4\nARG V=28.25\n",
                encoding="utf-8",
            )
            (app / "README.md").write_text(
                "| Tag | Currently | Architectures |\n"
                "|---|---|---|\n"
                "|[28_25-oe2403sp4](https://example.com/openjdk/28.25/24.03-lts-sp4/Dockerfile)| OpenJDK 28.25 on openEuler 24.03-LTS-SP4 | amd64, arm64 |\n",
                encoding="utf-8",
            )
            (app / "doc").mkdir()
            (app / "doc" / "image-info.yml").write_text(
                "tags: |\n"
                "  | Tag | Currently | Architectures |\n"
                "  |---|---|---|\n"
                "  |[28_25-oe2403sp4](https://example.com/openjdk/28.25/24.03-lts-sp4/Dockerfile)| OpenJDK 28.25 on openEuler 24.03-LTS-SP4 | amd64, arm64 |\n",
                encoding="utf-8",
            )
            (app / "meta.yml").write_text(
                "28.25-oe2403sp4:\n  path: 28.25/24.03-lts-sp4/Dockerfile\n",
                encoding="utf-8",
            )

            plan = version_upgrade.plan_upgrade(app, target_version="28.26")
            version_upgrade.apply_upgrade(
                app, plan, "28.26", _new_dockerfile("28.26")
            )

            readme = (app / "README.md").read_text(encoding="utf-8")
            self.assertIn("[28_26-oe2403sp4]", readme)
            self.assertIn("openjdk/28.26/24.03-lts-sp4/Dockerfile", readme)
            self.assertIn("OpenJDK 28.26 on openEuler", readme)
            self.assertIn("[28_25-oe2403sp4]", readme)
            self.assertIn("openjdk/28.25/24.03-lts-sp4/Dockerfile", readme)

            info = (app / "doc" / "image-info.yml").read_text(encoding="utf-8")
            self.assertIn("[28_26-oe2403sp4]", info)
            self.assertIn("[28_25-oe2403sp4]", info)

    def test_hash_directories_still_append_a_version_row(self) -> None:
        """目录名是提交短哈希时，版本表也要追加上新行。

        scann 的 plan 按「最高纯数字目录」选到了 1.4.2，可 README / image-info
        的版本表里只有 cf993d2/03ac4dc 这类短哈希行，没有 1.4.2。以前逐字替换
        这条路径直接空转，PR 里就只剩 Dockerfile 和 meta.yml，image-info 没变。
        """
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "Others" / "scann"
            for name in ("cf993d2", "1.4.2"):
                image = app / name / "24.03-lts-sp4"
                image.mkdir(parents=True)
                (image / "Dockerfile").write_text(
                    "FROM openeuler/openeuler:24.03-lts-sp4\n"
                    f"ARG VERSION={name}\n",
                    encoding="utf-8",
                )
            row = (
                "|[cf993d2-oe2403sp4](https://example.com/scann/cf993d2/"
                "24.03-lts-sp4/Dockerfile)| scann cf993d2 on openEuler "
                "24.03-LTS-SP4 | amd64, arm64 |"
            )
            (app / "README.md").write_text(
                "| Tag | Currently | Architectures |\n"
                "|---|---|---|\n"
                f"{row}\n",
                encoding="utf-8",
            )
            (app / "doc").mkdir()
            (app / "doc" / "image-info.yml").write_text(
                "tags: |\n"
                "  | Tag | Currently | Architectures |\n"
                "  |---|---|---|\n"
                f"  {row}\n",
                encoding="utf-8",
            )
            (app / "meta.yml").write_text(
                "cf993d2-oe2403sp4:\n  path: cf993d2/24.03-lts-sp4/Dockerfile\n",
                encoding="utf-8",
            )

            plan = version_upgrade.plan_upgrade(
                app, target_version="78dddb1", target_os="24.03-LTS-SP4"
            )
            # plan 会选到纯数字目录，而版本表里没有它
            self.assertEqual(plan.old_version, "1.4.2")

            changed = version_upgrade.apply_upgrade(
                app, plan, "78dddb1", _new_dockerfile("78dddb1")
            )

            relative = {path.relative_to(app).as_posix() for path in changed}
            self.assertIn("README.md", relative)
            self.assertIn("doc/image-info.yml", relative)

            readme = (app / "README.md").read_text(encoding="utf-8")
            self.assertIn("scann 78dddb1 on openEuler 24.03-LTS-SP4", readme)
            self.assertIn("scann cf993d2 on openEuler 24.03-LTS-SP4", readme)
            info = (app / "doc" / "image-info.yml").read_text(encoding="utf-8")
            self.assertIn("scann 78dddb1 on openEuler 24.03-LTS-SP4", info)
            self.assertIn("scann cf993d2 on openEuler 24.03-LTS-SP4", info)

    def test_tableless_readme_is_left_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            (app / "README.md").write_text(
                "```\ndocker run myapp:2.1.0\n```\n", encoding="utf-8"
            )
            # 没有 doc/image-info.yml 时只需处理 README；存在但无版本表由
            # test_image_info_without_a_version_row_fails_closed 覆盖。
            (app / "doc" / "image-info.yml").unlink()
            plan = version_upgrade.plan_upgrade(app)

            version_upgrade.apply_upgrade(
                app, plan, "2.2.0", _new_dockerfile("2.2.0")
            )

            self.assertEqual(
                (app / "README.md").read_text(encoding="utf-8"),
                "```\ndocker run myapp:2.1.0\n```\n",
            )

    def test_image_info_without_a_version_row_fails_closed(self) -> None:
        """doc/image-info.yml 存在却没有版本表时必须失败，不能静默漏登记。

        升级 PR 的正文承诺「doc/image-info.yml 追加新版本条目」；如果拿不到
        可复制的模板行却仍然推送分支，就会产出一个「声称已登记、实际没有」
        的 PR。此时应清理半成品目录并报错。
        """
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            (app / "doc" / "image-info.yml").write_text(
                "version: 2.1.0\n", encoding="utf-8"
            )
            plan = version_upgrade.plan_upgrade(app)

            with self.assertRaises(version_upgrade.UpgradeError) as caught:
                version_upgrade.apply_upgrade(
                    app, plan, "2.2.0", _new_dockerfile("2.2.0")
                )

            self.assertIn("doc/image-info.yml", str(caught.exception))
            # fail closed：半成品版本目录与元数据改动都要回滚
            self.assertFalse(
                (app / "2.2.0" / "22.03-lts-sp3" / "Dockerfile").exists()
            )
            self.assertNotIn(
                "2.2.0-oe2203sp3",
                (app / "meta.yml").read_text(encoding="utf-8"),
            )

    def test_missing_image_info_is_skipped(self) -> None:
        """没有 doc/image-info.yml 的应用照常升级，不因为没有该文件而失败。"""
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            (app / "doc" / "image-info.yml").unlink()
            plan = version_upgrade.plan_upgrade(app)

            changed = version_upgrade.apply_upgrade(
                app, plan, "2.2.0", _new_dockerfile("2.2.0")
            )

            relative = {path.relative_to(app).as_posix() for path in changed}
            self.assertIn("2.2.0/22.03-lts-sp3/Dockerfile", relative)
            self.assertIn("meta.yml", relative)
            self.assertNotIn("doc/image-info.yml", relative)

    def test_generated_dockerfile_is_not_mechanically_replaced(self) -> None:
        """AI 产出的构建方式必须原样落盘，不能被旧文件的版本替换覆盖。"""
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            custom = (
                "FROM openeuler/openeuler:24.03-lts-sp4\n"
                "ARG VERSION=2.2.0\n"
                "RUN git clone --branch v2.2.0 https://example.com/other-source.git\n"
            )
            version_upgrade.apply_upgrade(app, plan, "2.2.0", custom)

            written = (app / "2.2.0" / "22.03-lts-sp3" / "Dockerfile").read_text(
                encoding="utf-8"
            )
            self.assertIn("git clone --branch v2.2.0", written)
            self.assertIn(version_upgrade._CACHE_CLEAN_MARKER, written)
            self.assertNotIn("myapp-2.2.0.tar.gz", written)

    def test_same_version_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            with pytest.raises(version_upgrade.UpgradeError):
                version_upgrade.apply_upgrade(app, plan, "2.1.0", _new_dockerfile("2.1.0"))

    def test_existing_target_directory_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            (app / "2.2.0" / "22.03-lts-sp3").mkdir(parents=True)
            with pytest.raises(version_upgrade.UpgradeError):
                version_upgrade.apply_upgrade(app, plan, "2.2.0", _new_dockerfile("2.2.0"))

    def test_hash_version_uses_short_directory_and_tag(self) -> None:
        full = "b1acf3c01cc914729fe188dfc8ed761858028d4f"
        with tempfile.TemporaryDirectory() as tmp:
            app = Path(tmp) / "Others" / "webbench"
            image = app / "1.5" / "24.03-lts-sp4"
            image.mkdir(parents=True)
            (image / "Dockerfile").write_text(
                "FROM openeuler/openeuler:24.03-lts-sp4\nARG VERSION=1.5\n",
                encoding="utf-8",
            )
            (app / "meta.yml").write_text(
                "1.5-oe2403sp4:\n  path: 1.5/24.03-lts-sp4/Dockerfile\n",
                encoding="utf-8",
            )
            plan = version_upgrade.plan_upgrade(app, target_version="fb32cae")
            version_upgrade.apply_upgrade(
                app,
                plan,
                "fb32cae",
                f"FROM openeuler/openeuler:24.03-lts-sp4\nARG VERSION={full}\n",
                match_version=full,
            )

            self.assertTrue(
                (app / "fb32cae" / "24.03-lts-sp4" / "Dockerfile").is_file()
            )
            self.assertFalse((app / full).exists())
            meta = (app / "meta.yml").read_text(encoding="utf-8")
            self.assertIn("fb32cae-oe2403sp4:", meta)
            self.assertIn("path: fb32cae/24.03-lts-sp4/Dockerfile", meta)

    def test_generated_dockerfile_without_new_version_fails_closed_and_cleans_up(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            with pytest.raises(version_upgrade.UpgradeError, match="目标版本"):
                version_upgrade.apply_upgrade(
                    app, plan, "2.2.0", _new_dockerfile("9.9.9")
                )
            self.assertFalse((app / "2.2.0" / "22.03-lts-sp3").exists())

    def test_empty_generated_dockerfile_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            with pytest.raises(version_upgrade.UpgradeError, match="为空"):
                version_upgrade.apply_upgrade(app, plan, "2.2.0", "   \n")

    def test_missing_meta_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            app = _build_app(Path(tmp))
            plan = version_upgrade.plan_upgrade(app)
            (app / "meta.yml").unlink()
            with pytest.raises(version_upgrade.UpgradeError, match="meta.yml"):
                version_upgrade.apply_upgrade(app, plan, "2.2.0", _new_dockerfile("2.2.0"))
            self.assertFalse((app / "2.2.0" / "22.03-lts-sp3").exists())


class EnsureRepoCacheCleanedTest(unittest.TestCase):
    def test_injects_after_every_from(self) -> None:
        text = (
            "FROM openeuler/openeuler:24.03-lts-sp4 AS builder\n"
            "RUN dnf install -y gcc\n"
            "FROM openeuler/openeuler:24.03-lts-sp4\n"
            "RUN dnf install -y busybox\n"
        )
        out = version_upgrade.ensure_repo_cache_cleaned(text)
        self.assertEqual(out.count(version_upgrade._CACHE_CLEAN_MARKER), 2)
        self.assertIn(
            "FROM openeuler/openeuler:24.03-lts-sp4\n"
            + version_upgrade._CACHE_CLEAN_RUN,
            out,
        )
        self.assertIn("dnf clean all", out)
        self.assertIn("rm -rf /var/cache/dnf", out)
        self.assertIn("skip_if_unavailable=True", out)

    def test_is_idempotent(self) -> None:
        text = "FROM x\nRUN dnf install -y gcc\n"
        once = version_upgrade.ensure_repo_cache_cleaned(text)
        twice = version_upgrade.ensure_repo_cache_cleaned(once)
        self.assertEqual(once, twice)

    def test_skips_scratch_stage(self) -> None:
        text = "FROM scratch\nCOPY --from=build /x /x\n"
        self.assertEqual(
            version_upgrade.ensure_repo_cache_cleaned(text), text
        )


class CheckDockerfileTest(unittest.TestCase):
    def test_accepts_v_prefixed_and_bare_versions(self) -> None:
        self.assertEqual(version_upgrade.check_dockerfile(_new_dockerfile("2.2.0"), "2.2.0"), [])
        self.assertEqual(
            version_upgrade.check_dockerfile(
                "FROM x\nARG VERSION=v2.2.0\n", "2.2.0"
            ),
            [],
        )

    def test_rejects_missing_from_and_wrong_version(self) -> None:
        self.assertIn("FROM", version_upgrade.check_dockerfile("ARG VERSION=2.2.0\n", "2.2.0")[0])
        findings = version_upgrade.check_dockerfile("FROM x\nARG VERSION=2.1.0\n", "2.2.0")
        self.assertTrue(any("2.2.0" in item for item in findings))

    def test_inline_arm_helper_write_must_become_aarch64_patch(self) -> None:
        # 12.3 已提取成 aarch64.patch，13.2 从内联的 9.22 复制后把改动退回内联。
        inline = (
            "FROM x\n"
            "ARG VERSION=2.2.0\n"
            "RUN printf '%s\\n' \\\n"
            "    'if not is_aarch64(): sys.exit(0)' \\\n"
            "    > /tmp/patch_rcpc.py\n"
            "RUN python3 /tmp/patch_rcpc.py /opt/bin/app\n"
        )
        findings = version_upgrade.check_dockerfile(inline, "2.2.0")
        self.assertTrue(any("patch_rcpc.py" in item for item in findings))
        self.assertTrue(any("aarch64.patch" in item for item in findings))

    def test_architecture_mapping_and_neutral_helpers_are_not_flagged(self) -> None:
        for text in (
            "FROM x\nARG VERSION=2.2.0\n"
            "RUN if [ \"$TARGETARCH\" = \"arm64\" ]; then BUILDARCH=arm64; fi; \\\n"
            "    curl -o /tmp/app.tgz https://e/x-arm64.tgz\n",
            "FROM x\nARG VERSION=2.2.0\n"
            "RUN echo 'I2VjaG8gaGkK' | base64 -d > /tmp/fix_getdeps.py\n",
        ):
            with self.subTest(text=text):
                self.assertEqual(
                    version_upgrade.check_dockerfile(text, "2.2.0"), []
                )

    def test_keeps_the_extracted_patch_form(self) -> None:
        text = (
            "FROM x\nARG VERSION=2.2.0\n"
            "COPY aarch64.patch /tmp/aarch64.patch\n"
            "RUN cd /tmp && patch -p1 < aarch64.patch\n"
        )
        patch = (
            "diff --git a/patch_rcpc.py b/patch_rcpc.py\n"
            "new file mode 100644\n"
            "--- /dev/null\n"
            "+++ b/patch_rcpc.py\n"
            "@@ -0,0 +1 @@\n"
            "+print('aarch64')\n"
        )
        self.assertEqual(
            version_upgrade.check_dockerfile(text, "2.2.0", patch), []
        )

    def test_inline_write_alongside_a_patch_is_still_rejected(self) -> None:
        # 同时内联 + patch 会让 ARM 修改应用两次，必须只保留 patch 一种形态。
        text = (
            "FROM x\nARG VERSION=2.2.0\n"
            "COPY aarch64.patch /tmp/aarch64.patch\n"
            "RUN cd /tmp && patch -p1 < aarch64.patch\n"
            "RUN printf '%s\\n' \\\n"
            "    'print(\"aarch64\")' > /tmp/patch_rcpc.py\n"
        )
        patch = (
            "diff --git a/patch_rcpc.py b/patch_rcpc.py\n"
            "new file mode 100644\n"
            "--- /dev/null\n"
            "+++ b/patch_rcpc.py\n"
            "@@ -0,0 +1 @@\n"
            "+print('aarch64')\n"
        )
        findings = version_upgrade.check_dockerfile(text, "2.2.0", patch)
        self.assertTrue(any("只通过 aarch64.patch 应用一次" in item for item in findings))

    def test_accepts_bare_dockerfile_when_target_version_has_v_prefix(self) -> None:
        # Gradle 的 release tag 是 v9.9.3，但 ARG 与下载路径写 9.9.3。
        self.assertEqual(
            version_upgrade.check_dockerfile(
                _new_dockerfile("9.9.3"), "v9.9.3"
            ),
            [],
        )
        self.assertEqual(
            version_upgrade.check_dockerfile(
                "FROM x\nARG VERSION=v9.9.3\n", "v9.9.3"
            ),
            [],
        )
        self.assertTrue(
            version_upgrade.check_dockerfile(
                "FROM x\nARG VERSION=9.9.2\n", "v9.9.3"
            )
        )

    def test_accepts_full_hash_when_naming_uses_short_hash(self) -> None:
        full = "fb32cae86117254cb27c4695e6aa77299724d62d"

        self.assertEqual(
            version_upgrade.check_dockerfile(
                f"FROM x\nARG VERSION={full}\n", "fb32cae"
            ),
            [],
        )
        # 短哈希与完整哈希不同源时仍然拒绝
        self.assertTrue(
            version_upgrade.check_dockerfile(
                "FROM x\nARG VERSION=b1acf3c01cc914729fe188dfc8ed761858028d4f\n",
                "fb32cae",
            )
        )
