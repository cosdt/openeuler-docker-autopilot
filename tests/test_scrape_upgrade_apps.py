"""软件清单重写：保留人工维护的表头与换行符。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.utils import scrape_upgrade_apps  # noqa: E402

_ENTRIES = [{"name": "demo", "conda": {"package": "demo"}}]


class WriteYamlTest(unittest.TestCase):
    def test_preserves_hand_edited_header_and_crlf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "upgrade-apps.yml"
            original = (
                "# 人工维护的表头\r\n"
                "# 正式入口由 【自动升级需求】Issue 提供版本和上游证据；\r\n"
                "apps:\r\n"
                "- name: old\r\n"
                "  conda:\r\n"
                "    package: old\r\n"
            )
            out.write_bytes(original.encode("utf-8"))

            scrape_upgrade_apps.write_yaml(_ENTRIES, out)

            written = out.read_bytes().decode("utf-8")
            self.assertTrue(written.startswith(
                "# 人工维护的表头\r\n"
                "# 正式入口由 【自动升级需求】Issue 提供版本和上游证据；\r\n"
            ))
            self.assertNotIn("\n", written.replace("\r\n", ""))
            self.assertIn("- name: demo", written)

    def test_writes_default_header_for_a_new_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "upgrade-apps.yml"

            scrape_upgrade_apps.write_yaml(_ENTRIES, out, domain="kunpeng")

            written = out.read_text(encoding="utf-8")
            self.assertIn("# 场景二（应用自动升级）的软件清单", written)
            self.assertIn("# create: 两库都没有", written)
            self.assertIn("（看板 kunpeng 域）", written)
            self.assertIn("- name: demo", written)

    def test_existing_file_is_read_without_newline_kwarg(self) -> None:
        """Runner 上是 CPython 3.11，``read_text`` 不接受 ``newline`` 参数。

        2026-12-07 的 conda 回退 job 就是在这里 TypeError 失败的；本地
        Python 3.13+ 支持该参数，掩盖了问题，所以显式断言不再使用它。
        """
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "upgrade-apps.yml"
            out.write_bytes(
                "# 人工表头\r\napps:\r\n- name: old\r\n".encode("utf-8")
            )

            def reject_newline_kwarg(*args, **kwargs):
                if "newline" in kwargs:
                    raise TypeError(
                        "Path.read_text() got an unexpected keyword "
                        "argument 'newline'"
                    )
                return Path.read_text(*args, **kwargs)

            with mock.patch.object(Path, "read_text", reject_newline_kwarg):
                scrape_upgrade_apps.write_yaml(_ENTRIES, out)

            written = out.read_bytes().decode("utf-8")
            self.assertTrue(written.startswith("# 人工表头\r\n"))
            self.assertIn("- name: demo", written)


class AliasTest(unittest.TestCase):
    def test_metadata_carries_aliases(self) -> None:
        metadata = scrape_upgrade_apps._metadata(
            {"aliases": ["cpython", " ", "CPython"], "version": "3.15.3"}
        )
        self.assertEqual(metadata["aliases"], ["cpython", "CPython"])
        self.assertEqual(metadata["version"], "3.15.3")

    def test_metadata_accepts_a_single_alias_string(self) -> None:
        metadata = scrape_upgrade_apps._metadata({"aliases": "cpython"})
        self.assertEqual(metadata["aliases"], ["cpython"])

    def test_existing_indexes_match_by_alias(self) -> None:
        entries = [
            {
                "name": "Python",
                "aliases": ["cpython"],
                "docker": {"app": "python", "domain": "Others"},
                "conda": {"package": "python"},
            }
        ]
        by_name, _, _ = scrape_upgrade_apps._existing_indexes(entries)
        self.assertIs(by_name["cpython"], entries[0])
        self.assertIs(by_name["python"], entries[0])


if __name__ == "__main__":
    unittest.main()
