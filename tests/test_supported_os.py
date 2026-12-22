"""长期支持 openEuler 配置读取单测。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.lib.supported_os import (  # noqa: E402
    SupportedOsError,
    load_supported_os,
    other_supported_os,
)


class SupportedOsTest(unittest.TestCase):
    def test_repository_config_lists_current_lts_versions(self) -> None:
        versions = load_supported_os()
        self.assertEqual(
            versions,
            ["24.03-lts-sp4", "24.03-lts-sp3", "22.03-lts-sp4"],
        )

    def test_other_supported_os_removes_primary_case_insensitively(self) -> None:
        self.assertEqual(
            other_supported_os("24.03-LTS-SP4"),
            ["24.03-lts-sp3", "22.03-lts-sp4"],
        )
        self.assertEqual(
            other_supported_os("22.03-lts-sp4"),
            ["24.03-lts-sp4", "24.03-lts-sp3"],
        )

    def test_custom_config_deduplicates_and_normalizes(self) -> None:
        with self.subTest("tempfile"):
            import tempfile

            with tempfile.TemporaryDirectory() as tmp:
                path = Path(tmp) / "supported-os.yml"
                path.write_text(
                    "supported_os:\n"
                    "  - 24.03-LTS-SP4\n"
                    "  - 24.03-lts-sp4\n"
                    "  - 22.03-LTS-SP4\n",
                    encoding="utf-8",
                )
                self.assertEqual(
                    load_supported_os(path),
                    ["24.03-lts-sp4", "22.03-lts-sp4"],
                )

    def test_invalid_config_fails_closed(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "supported-os.yml"
            path.write_text("supported_os: []\n", encoding="utf-8")
            with self.assertRaises(SupportedOsError):
                load_supported_os(path)
