"""各 openEuler 版本结果汇总文本单测。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.lib.upgrade_results import load_results, render_lines  # noqa: E402


class UpgradeResultsTest(unittest.TestCase):
    def test_load_and_render_are_neutral_and_deduplicated(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.json").write_text(
                json.dumps(
                    {
                        "app": "redis",
                        "os_version": "24.03-lts-sp4",
                        "status": "pr-created",
                        "pr_url": "https://gitcode.com/pr/1",
                    }
                ),
                encoding="utf-8",
            )
            (root / "b.json").write_text(
                json.dumps(
                    {
                        "app": "redis",
                        "os_version": "22.03-lts-sp4",
                        "status": "validation-failed",
                    }
                ),
                encoding="utf-8",
            )
            (root / "c.json").write_text(
                json.dumps(
                    {
                        "app": "redis",
                        "os_version": "24.03-lts-sp3",
                        "status": "generation-failed",
                    }
                ),
                encoding="utf-8",
            )
            results = load_results(root)
            lines = render_lines(results)
            text = "\n".join(lines)
            self.assertIn("`24.03-lts-sp4`：已创建 PR", text)
            self.assertIn("`22.03-lts-sp4`：验证未通过，未创建 PR", text)
            self.assertIn("`24.03-lts-sp3`：Dockerfile 生成失败，跳过", text)
            self.assertNotIn("主", text)
            self.assertNotIn("次", text)
            self.assertNotIn("secondary", text)
            self.assertNotIn("primary", text)

    def test_prefers_complete_result_for_duplicate_os(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "1.json").write_text(
                json.dumps(
                    {
                        "app": "redis",
                        "os_version": "24.03-lts-sp3",
                        "status": "validation-failed",
                    }
                ),
                encoding="utf-8",
            )
            (root / "2.json").write_text(
                json.dumps(
                    {
                        "app": "redis",
                        "os_version": "24.03-lts-sp3",
                        "status": "pr-created",
                        "pr_url": "https://gitcode.com/pr/2",
                    }
                ),
                encoding="utf-8",
            )
            results = load_results(root)
            self.assertEqual(len(results), 1)
            self.assertEqual(results[0]["status"], "pr-created")
