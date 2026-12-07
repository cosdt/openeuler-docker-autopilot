"""软件清单重写：保留人工维护的表头与换行符。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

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


if __name__ == "__main__":
    unittest.main()
