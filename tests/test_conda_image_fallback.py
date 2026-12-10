"""conda 渠道缺产物回退到 docker 新建镜像的单测。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.harness import conda_image_fallback  # noqa: E402


def _write_apps(path: Path, *, docker: bool = False, source_url: str = "https://github.com/example/demo") -> None:
    docker_block = "  docker:\n    app: demo\n    domain: Others\n" if docker else ""
    path.write_text(
        "apps:\n"
        "- name: Demo\n"
        "  conda:\n"
        "    package: demo\n"
        + docker_block
        + "  version: 1.5.4\n"
        + (f"  source_url: {source_url}\n" if source_url else ""),
        encoding="utf-8",
    )


def _fallback(**overrides) -> dict:
    item = {
        "name": "Demo",
        "package": "demo",
        "version": "1.5.5",
        "os_version": "24.03-LTS-SP4",
        "arches": ["x86_64", "aarch64"],
        "channel": "conda-forge",
        "missing": ["aarch64"],
        "reason": "conda-forge 渠道缺 aarch64(linux-aarch64) 产物",
        "source_url": "https://github.com/example/demo",
        "docker": {},
    }
    item.update(overrides)
    return item


class PlanDispatchesTest(unittest.TestCase):
    def test_adds_create_target_to_existing_conda_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            apps = Path(tmp) / "upgrade-apps.yml"
            _write_apps(apps)
            entries = conda_image_fallback.load_apps(apps)
            dispatches, skipped, changed = conda_image_fallback.plan_dispatches(
                entries,
                [_fallback()],
                {"demo": {"app": "demo", "domain": "HPC", "reason": "科学计算"}},
            )

        self.assertEqual(skipped, [])
        self.assertEqual(changed, 1)
        self.assertEqual(len(dispatches), 1)
        self.assertEqual(dispatches[0]["app"], "demo")
        self.assertEqual(dispatches[0]["domain"], "HPC")
        self.assertEqual(dispatches[0]["os_version"], "24.03-lts-sp4")
        self.assertEqual(
            entries[0]["create"], {"app": "demo", "domain": "HPC"}
        )

    def test_docker_target_is_left_to_the_upgrade_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            apps = Path(tmp) / "upgrade-apps.yml"
            _write_apps(apps, docker=True)
            entries = conda_image_fallback.load_apps(apps)
            dispatches, skipped, changed = conda_image_fallback.plan_dispatches(
                entries, [_fallback()], {}
            )

        self.assertEqual(dispatches, [])
        self.assertEqual(changed, 0)
        self.assertEqual(len(skipped), 1)
        self.assertIn("docker", skipped[0]["reason"])

    def test_missing_source_url_is_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            apps = Path(tmp) / "upgrade-apps.yml"
            _write_apps(apps, source_url="")
            entries = conda_image_fallback.load_apps(apps)
            dispatches, skipped, _ = conda_image_fallback.plan_dispatches(
                entries, [_fallback(source_url="")], {}
            )

        self.assertEqual(dispatches, [])
        self.assertEqual(len(skipped), 1)
        self.assertIn("上游 HTTPS", skipped[0]["reason"])

    def test_issue_source_url_is_used_when_manifest_lacks_it(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            apps = Path(tmp) / "upgrade-apps.yml"
            _write_apps(apps, source_url="")
            entries = conda_image_fallback.load_apps(apps)
            dispatches, skipped, _ = conda_image_fallback.plan_dispatches(
                entries,
                [_fallback(source_url="https://github.com/example/demo")],
                {"demo": {"app": "demo", "domain": "HPC", "reason": ""}},
            )

        self.assertEqual(skipped, [])
        self.assertEqual(
            dispatches[0]["source_url"], "https://github.com/example/demo"
        )

    def test_unknown_or_internal_domain_falls_back_to_others(self) -> None:
        allowed = set(conda_image_fallback._SUPPORTED_DOMAINS.split(", "))
        self.assertNotIn("Base", allowed)
        self.assertNotIn("Distroless", allowed)
        self.assertEqual(
            allowed,
            {
                "AI",
                "Bigdata",
                "Cloud",
                "Database",
                "HPC",
                "Others",
                "Security",
                "Storage",
            },
        )
        for domain in ("NotADomain", "Base", "Distroless", ""):
            with self.subTest(domain=domain):
                with tempfile.TemporaryDirectory() as tmp:
                    apps = Path(tmp) / "upgrade-apps.yml"
                    _write_apps(apps)
                    entries = conda_image_fallback.load_apps(apps)
                    dispatches, _, _ = conda_image_fallback.plan_dispatches(
                        entries,
                        [_fallback()],
                        {
                            "demo": {
                                "app": "demo",
                                "domain": domain,
                                "reason": "",
                            }
                        },
                    )

                self.assertEqual(dispatches[0]["domain"], "Others")

    def test_dispatch_uses_create_new_images_workflow(self) -> None:
        with mock.patch.object(
            conda_image_fallback, "_api", return_value=(204, {})
        ) as api:
            conda_image_fallback.dispatch_images(
                [
                    {
                        "app": "demo",
                        "version": "1.5.5",
                        "os_version": "24.03-lts-sp4",
                        "domain": "HPC",
                        "source_url": "https://github.com/example/demo",
                    }
                ],
                repo="cosdt/openeuler-docker-autopilot",
                ref="main",
                token="token",
            )

        args = api.call_args.args
        self.assertEqual(args[0], "POST")
        self.assertIn("create_new_images.yml/dispatches", args[1])
        self.assertEqual(args[3]["ref"], "main")
        self.assertEqual(args[3]["inputs"]["operation"], "scenario_one")
        self.assertEqual(args[3]["inputs"]["app"], "demo")
        self.assertEqual(args[3]["inputs"]["domain"], "HPC")


class PublishManifestTest(unittest.TestCase):
    def test_draft_pr_keeps_the_manifest_held_until_the_image_is_delivered(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            apps = root / "upgrade-apps.yml"
            _write_apps(apps)
            with mock.patch.object(
                conda_image_fallback, "_git"
            ), mock.patch.object(
                conda_image_fallback, "_open_pr", return_value="https://x/pull/1"
            ) as open_pr:
                conda_image_fallback.publish_manifest(
                    workspace=root,
                    apps_file=apps,
                    repo="owner/repo",
                    token="token",
                    base="main",
                    branch="auto/conda-fallback/1-1",
                    run_url="",
                )

        self.assertTrue(open_pr.call_args.kwargs["draft"])
        self.assertIn("draft", open_pr.call_args.kwargs["body"])

    def test_permission_denied_keeps_the_pushed_branch_and_does_not_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            apps = root / "upgrade-apps.yml"
            _write_apps(apps)
            with mock.patch.object(
                conda_image_fallback, "_git"
            ), mock.patch.object(
                conda_image_fallback,
                "_open_pr",
                side_effect=conda_image_fallback.PullRequestPermissionError(
                    "GitHub Actions is not permitted to create or approve "
                    "pull requests."
                ),
            ), mock.patch.object(
                conda_image_fallback, "report_missing_pr_permission"
            ) as warn:
                url = conda_image_fallback.publish_manifest(
                    workspace=root,
                    apps_file=apps,
                    repo="owner/repo",
                    token="token",
                    base="main",
                    branch="auto/conda-fallback/1-1",
                    run_url="",
                )

        self.assertEqual(url, "")
        warn.assert_called_once()
        self.assertEqual(
            warn.call_args.kwargs["target"], "auto/conda-fallback/1-1"
        )
        self.assertEqual(warn.call_args.kwargs["repo"], "owner/repo")
        self.assertEqual(warn.call_args.kwargs["base"], "main")


class RunTest(unittest.TestCase):
    def test_writes_classified_dispatches_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            apps = root / "upgrade-apps.yml"
            _write_apps(apps)
            output = root / "dispatches.json"
            with mock.patch.object(
                conda_image_fallback,
                "classify_fallbacks",
                return_value={
                    "demo": {"app": "demo", "domain": "HPC", "reason": "ok"}
                },
            ), mock.patch.object(
                conda_image_fallback, "dispatch_images"
            ) as dispatch:
                summary = conda_image_fallback.run(
                    fallbacks=[_fallback()],
                    apps_file=apps,
                    classified_out=output,
                    workspace=root,
                    executable="/bin/true",
                    api_key="key",
                    dispatch=True,
                    repo="owner/repo",
                    token="token",
                    base="main",
                )

            self.assertEqual(
                json.loads(output.read_text(encoding="utf-8")),
                summary["dispatches"],
            )
            dispatch.assert_called_once()
            parsed = yaml.safe_load(apps.read_text(encoding="utf-8"))
            self.assertEqual(
                parsed["apps"][0]["create"], {"app": "demo", "domain": "HPC"}
            )
            self.assertEqual(summary["manifest_changed"], 1)

    def test_no_fallbacks_writes_empty_list(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            apps = root / "upgrade-apps.yml"
            _write_apps(apps)
            output = root / "dispatches.json"
            summary = conda_image_fallback.run(
                fallbacks=[],
                apps_file=apps,
                classified_out=output,
                workspace=root,
            )

            self.assertEqual(summary["dispatches"], [])
            self.assertEqual(
                json.loads(output.read_text(encoding="utf-8")), []
            )


if __name__ == "__main__":
    unittest.main()
