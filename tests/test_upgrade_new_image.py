"""场景二清单外软件调用场景一新建并写入清单的单测。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.harness import upgrade_new_image  # noqa: E402


def _item(**overrides) -> dict:
    item = {
        "name": "new-app",
        "app": "new-app",
        "domain": "Others",
        "version": "1.2.3",
        "os_version": "24.03-lts-sp4",
        "source_url": "https://github.com/example/new-app",
        "register": True,
        "classify_domain": True,
    }
    item.update(overrides)
    return item


class ResolveDomainTest(unittest.TestCase):
    def test_non_classified_item_keeps_its_domain(self) -> None:
        domain = upgrade_new_image.resolve_domain(
            _item(domain="Database", classify_domain=False)
        )
        self.assertEqual(domain, "Database")

    def test_classified_item_uses_ai_domain(self) -> None:
        with mock.patch.object(
            upgrade_new_image.conda_image_fallback,
            "classify_fallbacks",
            return_value={"new-app": {"domain": "AI", "app": "new-app"}},
        ):
            domain = upgrade_new_image.resolve_domain(
                _item(), executable="/bin/true", api_key="key"
            )
        self.assertEqual(domain, "AI")

    def test_classification_failure_falls_back_to_others(self) -> None:
        with mock.patch.object(
            upgrade_new_image.conda_image_fallback,
            "classify_fallbacks",
            side_effect=RuntimeError("agent failed"),
        ):
            domain = upgrade_new_image.resolve_domain(
                _item(), executable="/bin/true", api_key="key"
            )
        self.assertEqual(domain, "Others")

    def test_missing_credentials_fall_back_to_others(self) -> None:
        domain = upgrade_new_image.resolve_domain(
            _item(domain=""), executable="", api_key=""
        )
        self.assertEqual(domain, "Others")


class FindDispatchedRunTest(unittest.TestCase):
    def test_matches_title_and_ignores_older_same_title(self) -> None:
        item = _item()
        title = upgrade_new_image.expected_display_title(item)
        runs = [
            {
                "id": 1,
                "display_title": title,
                "created_at": "2026-01-01T00:00:00Z",
                "html_url": "https://github.com/o/r/actions/runs/1",
            },
            {
                "id": 2,
                "display_title": title,
                "created_at": "2026-01-01T01:00:00Z",
                "html_url": "https://github.com/o/r/actions/runs/2",
            },
            {
                "id": 3,
                "display_title": "scenario_one / other 1.0 / 24.03-lts-sp4",
                "created_at": "2026-01-01T01:00:00Z",
            },
        ]
        found = upgrade_new_image.find_dispatched_run(
            runs,
            item=item,
            dispatched_after="2026-01-01T01:00:00Z",
        )
        self.assertIsNotNone(found)
        self.assertEqual(found["id"], 2)

    def test_returns_none_when_only_older_runs_exist(self) -> None:
        item = _item()
        runs = [
            {
                "id": 1,
                "display_title": upgrade_new_image.expected_display_title(item),
                "created_at": "2026-01-01T00:00:00Z",
            }
        ]
        self.assertIsNone(
            upgrade_new_image.find_dispatched_run(
                runs,
                item=item,
                dispatched_after="2026-01-01T02:00:00Z",
            )
        )


class WaitForWorkflowRunTest(unittest.TestCase):
    def test_waits_for_completion_and_returns_success_url(self) -> None:
        item = _item()
        title = upgrade_new_image.expected_display_title(item)
        calls: list[str] = []

        def api_fn(method, url, token):
            calls.append(url)
            if "/workflows/" in url and url.endswith("/runs?event=workflow_dispatch&per_page=50"):
                return 200, {
                    "workflow_runs": [
                        {
                            "id": 42,
                            "display_title": title,
                            "created_at": "2026-01-01T00:00:00Z",
                            "html_url": "https://github.com/o/r/actions/runs/42",
                        }
                    ]
                }
            if url.endswith("/actions/runs/42"):
                if sum("/actions/runs/42" in call for call in calls) == 1:
                    return 200, {
                        "status": "in_progress",
                        "conclusion": None,
                        "html_url": "https://github.com/o/r/actions/runs/42",
                    }
                return 200, {
                    "status": "completed",
                    "conclusion": "success",
                    "html_url": "https://github.com/o/r/actions/runs/42",
                }
            raise AssertionError(url)

        with tempfile.TemporaryDirectory() as tmp:
            url_file = Path(tmp) / "run-url.txt"
            result = upgrade_new_image.wait_for_workflow_run(
                repo="owner/repo",
                workflow="create_new_images.yml",
                item=item,
                token="token",
                dispatched_after="2026-01-01T00:00:00Z",
                run_url_out=url_file,
                api_fn=api_fn,
                sleep=lambda _: None,
                timeout_seconds=10,
            )
            self.assertEqual(result["run_id"], 42)
            self.assertEqual(result["conclusion"], "success")
            self.assertEqual(
                url_file.read_text(encoding="utf-8"),
                "https://github.com/o/r/actions/runs/42",
            )

    def test_failed_scenario_one_raises(self) -> None:
        item = _item()
        title = upgrade_new_image.expected_display_title(item)

        def api_fn(method, url, token):
            if "/workflows/" in url:
                return 200, {
                    "workflow_runs": [
                        {
                            "id": 7,
                            "display_title": title,
                            "created_at": "2026-01-01T00:00:00Z",
                        }
                    ]
                }
            return 200, {
                "status": "completed",
                "conclusion": "failure",
                "html_url": "https://github.com/o/r/actions/runs/7",
            }

        with self.assertRaises(SystemExit) as raised:
            upgrade_new_image.wait_for_workflow_run(
                repo="owner/repo",
                workflow="create_new_images.yml",
                item=item,
                token="token",
                api_fn=api_fn,
                sleep=lambda _: None,
                timeout_seconds=10,
            )
        self.assertIn("失败", str(raised.exception))

    def test_wait_times_out_when_run_never_appears(self) -> None:
        now = [0.0]

        def fake_clock() -> float:
            return now[0]

        def fake_sleep(seconds: float) -> None:
            now[0] += seconds

        with self.assertRaises(SystemExit) as raised:
            upgrade_new_image.wait_for_workflow_run(
                repo="owner/repo",
                workflow="create_new_images.yml",
                item=_item(),
                token="token",
                api_fn=lambda method, url, token: (200, {"workflow_runs": []}),
                sleep=fake_sleep,
                clock=fake_clock,
                timeout_seconds=1,
                poll_seconds=10,
            )
        self.assertIn("超时", str(raised.exception))


class RegisterManifestTest(unittest.TestCase):
    def _apps_file(self, root: Path) -> Path:
        apps = root / "upgrade-apps.yml"
        apps.write_text(
            "# header\n"
            "apps:\n"
            "- name: existing\n"
            "  docker:\n"
            "    app: existing\n"
            "    domain: AI\n",
            encoding="utf-8",
        )
        return apps

    def test_register_entry_adds_docker_conda_and_source_url(self) -> None:
        entries = [{"name": "existing", "docker": {"app": "existing", "domain": "AI"}}]
        changed = upgrade_new_image.register_entry(
            entries,
            _item(conda_package="new-pkg"),
            domain="AI",
        )
        self.assertTrue(changed)
        self.assertEqual(
            entries[-1],
            {
                "name": "new-app",
                "docker": {"app": "new-app", "domain": "AI"},
                "conda": {"package": "new-pkg"},
                "source_url": "https://github.com/example/new-app",
            },
        )
        # 再次登记不重复追加
        again = upgrade_new_image.register_entry(entries, _item(), domain="AI")
        self.assertFalse(again)
        self.assertEqual(len(entries), 2)

    def test_register_entry_upgrades_existing_conda_create_entry(self) -> None:
        entries = [
            {
                "name": "Demo",
                "conda": {"package": "demo"},
                "create": {"app": "demo", "domain": "Others"},
            }
        ]
        changed = upgrade_new_image.register_entry(
            entries,
            _item(name="Demo", app="demo"),
            domain="HPC",
        )
        self.assertTrue(changed)
        self.assertEqual(
            entries[0]["docker"], {"app": "demo", "domain": "HPC"}
        )
        self.assertNotIn("create", entries[0])
        self.assertEqual(entries[0]["conda"], {"package": "demo"})

    def test_register_in_manifest_writes_and_publishes_after_success(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            apps = self._apps_file(root)
            calls: list[dict] = []

            def fake_publish(**kwargs):
                calls.append(kwargs)
                return ["upgrade-apps.yml"]

            result = upgrade_new_image.register_in_manifest(
                _item(conda_package="new-pkg"),
                domain="AI",
                apps_file=apps,
                workspace=root,
                repo="owner/repo",
                base="main",
                branch="auto/upgrade-register/1-1",
                run_url="https://github.com/owner/repo/actions/runs/1",
                publish_fn=fake_publish,
            )
            self.assertEqual(
                result, {"manifest_changed": True, "manifest_pushed": ["upgrade-apps.yml"]}
            )
            self.assertEqual(len(calls), 1)
            self.assertIn("scenario one", calls[0]["commit_subject"])
            self.assertIn("/actions/runs/1", calls[0]["commit_body"])
            parsed = yaml.safe_load(apps.read_text(encoding="utf-8"))
            by_name = {entry["name"]: entry for entry in parsed["apps"]}
            self.assertEqual(
                by_name["new-app"]["docker"],
                {"app": "new-app", "domain": "AI"},
            )
            self.assertEqual(by_name["new-app"]["conda"], {"package": "new-pkg"})
            self.assertTrue(apps.read_text(encoding="utf-8").startswith("# header\n"))

            # 清单已经包含该软件时不再写文件/推送
            again = upgrade_new_image.register_in_manifest(
                _item(conda_package="new-pkg"),
                domain="AI",
                apps_file=apps,
                workspace=root,
                repo="owner/repo",
                base="main",
                branch="auto/upgrade-register/1-1",
                publish_fn=fake_publish,
            )
            self.assertFalse(again["manifest_changed"])
            self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
