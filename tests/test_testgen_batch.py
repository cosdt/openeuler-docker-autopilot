"""场景四批量入口：列表归一、分批与调度行为。"""

from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.harness import testgen_batch  # noqa: E402


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    for domain, app, version in (
        ("Bigdata", "hudi", "1.0.0"),
        ("AI", "caffe", "2.0.0"),
    ):
        dockerfile = repo / domain / app / version / "24.03-lts-sp4" / "Dockerfile"
        dockerfile.parent.mkdir(parents=True)
        dockerfile.write_text(
            "FROM openeuler/openeuler:24.03-lts-sp4\n", encoding="utf-8"
        )
    subprocess.run(
        ["git", "init", "-b", "master"], cwd=repo, capture_output=True, check=True
    )
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.email", "t@example.com"],
        capture_output=True,
        check=True,
    )
    subprocess.run(
        ["git", "-C", str(repo), "config", "user.name", "t"],
        capture_output=True,
        check=True,
    )
    subprocess.run(["git", "-C", str(repo), "add", "-A"], capture_output=True, check=True)
    subprocess.run(
        ["git", "-C", str(repo), "commit", "-m", "init"],
        capture_output=True,
        check=True,
    )
    return repo


class NormalizeAppsTest(unittest.TestCase):
    def test_accepts_strings_objects_and_domain_prefix(self) -> None:
        items = testgen_batch.normalize_apps(
            '["caffe", "Bigdata/hudi", {"app": "Lance", "domain": "Bigdata"}, ""]'
        )
        self.assertEqual(
            items,
            [
                {"app": "caffe", "domain": ""},
                {"app": "hudi", "domain": "Bigdata"},
                {"app": "Lance", "domain": "Bigdata"},
            ],
        )

    def test_deduplicates_case_insensitively(self) -> None:
        items = testgen_batch.normalize_apps(
            [{"app": "hudi", "domain": "Bigdata"}, {"app": "Hudi", "domain": "bigdata"}]
        )
        self.assertEqual(len(items), 1)

    def test_rejects_non_array(self) -> None:
        with self.assertRaises(SystemExit):
            testgen_batch.normalize_apps('{"app": "caffe"}')


class SelectBatchTest(unittest.TestCase):
    def test_none_means_all(self) -> None:
        items = [{"app": str(i), "domain": ""} for i in range(7)]
        self.assertEqual(testgen_batch.select_batch(items, None, 6), items)

    def test_returns_only_requested_chunk(self) -> None:
        items = [{"app": str(i), "domain": ""} for i in range(7)]
        self.assertEqual(
            testgen_batch.select_batch(items, 1, 6),
            [{"app": "6", "domain": ""}],
        )


class PlanTest(unittest.TestCase):
    def setUp(self) -> None:
        import tempfile

        self._tmp = tempfile.TemporaryDirectory()
        self.repo = _init_repo(Path(self._tmp.name))

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_skips_existing_scripts_missing_apps_and_open_prs(self) -> None:
        test_script = self.repo / "AI" / "caffe" / "tests" / "test.sh"
        test_script.parent.mkdir(parents=True)
        test_script.write_text("#!/bin/bash\n", encoding="utf-8")

        entries = [
            {"app": "hudi", "domain": "Bigdata"},
            {"app": "caffe", "domain": "AI"},
            {"app": "ghost", "domain": "Bigdata"},
        ]
        with mock.patch.object(
            testgen_batch, "_has_open_pr", return_value=False
        ):
            planned, skipped = testgen_batch.plan(
                self.repo, entries, target_repo="openeuler/x", token="t"
            )

        self.assertEqual([item["app"] for item in planned], ["hudi"])
        reasons = {app: reason for app, reason in skipped}
        self.assertIn("已有功能测试脚本", reasons["caffe"])
        self.assertIn("找不到应用目录", reasons["ghost"])

    def test_open_pr_is_skipped(self) -> None:
        with mock.patch.object(testgen_batch, "_has_open_pr", return_value=True):
            planned, skipped = testgen_batch.plan(
                self.repo,
                [{"app": "hudi", "domain": "Bigdata"}],
                target_repo="openeuler/x",
                token="t",
            )
        self.assertEqual(planned, [])
        self.assertEqual(skipped[0][0], "hudi")


class RunTest(unittest.TestCase):
    def _item(self, app: str) -> dict:
        return {
            "app": app,
            "domain": "Bigdata",
            "version": "1.0.0",
            "os_version": "24.03-lts-sp4",
            "source_url": "",
        }

    def test_batches_are_processed_in_order(self) -> None:
        calls: list[str] = []

        def fake_run_one(item, worktree, **kwargs):
            calls.append(item["app"])
            return 0

        with (
            mock.patch.object(
                testgen_batch,
                "plan",
                return_value=(
                    [self._item("a"), self._item("b"), self._item("c")],
                    [("skip", "已有 open PR")],
                ),
            ),
            mock.patch.object(
                testgen_batch, "_run_one", side_effect=fake_run_one
            ),
        ):
            code = testgen_batch.run(
                repo_dir=Path("repo"),
                entries=[],
                target_repo="openeuler/x",
                base_branch="master",
                token="t",
                batch_size=2,
                concurrency=2,
            )

        self.assertEqual(code, 0)
        self.assertEqual(sorted(calls), ["a", "b", "c"])

    def test_failure_returns_non_zero(self) -> None:
        with (
            mock.patch.object(
                testgen_batch,
                "plan",
                return_value=([self._item("a")], []),
            ),
            mock.patch.object(
                testgen_batch,
                "_run_one",
                side_effect=RuntimeError("boom"),
            ),
        ):
            code = testgen_batch.run(
                repo_dir=Path("repo"),
                entries=[],
                target_repo="openeuler/x",
                base_branch="master",
                token="t",
            )
        self.assertEqual(code, 1)

    def test_missing_token_is_rejected(self) -> None:
        with self.assertRaises(SystemExit):
            testgen_batch.run(
                repo_dir=Path("repo"),
                entries=[],
                target_repo="openeuler/x",
                base_branch="master",
                token="",
            )


if __name__ == "__main__":
    unittest.main()
