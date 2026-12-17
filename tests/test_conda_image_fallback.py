"""conda 渠道缺产物回退到 docker 新建镜像的单测。"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
import uuid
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
        self.assertNotIn("Security", allowed)
        self.assertEqual(
            allowed,
            {
                "AI",
                "Bigdata",
                "Cloud",
                "Database",
                "HPC",
                "Others",
                "Storage",
            },
        )
        for domain in ("NotADomain", "Base", "Distroless", "Security", ""):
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
    def _repo(self, root: Path) -> tuple[Path, Path]:
        """bare origin + 一个检出，main 上已有一份待改的清单。"""
        origin = root / "origin.git"
        subprocess.run(
            ["git", "init", "--bare", str(origin)],
            check=True, capture_output=True,
        )
        workspace = root / "work"
        subprocess.run(
            ["git", "clone", str(origin), str(workspace)],
            check=True, capture_output=True,
        )
        for key, value in (
            ("user.name", "test"),
            ("user.email", "test@example.com"),
        ):
            subprocess.run(
                ["git", "-C", str(workspace), "config", key, value],
                check=True, capture_output=True,
            )
        apps = workspace / "upgrade-apps.yml"
        _write_apps(apps)
        subprocess.run(
            ["git", "-C", str(workspace), "add", apps.name],
            check=True, capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(workspace), "commit", "-m", "init"],
            check=True, capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(workspace), "push", "origin", "HEAD:main"],
            check=True, capture_output=True,
        )
        subprocess.run(
            ["git", "-C", str(workspace), "branch", "--set-upstream-to=origin/main"],
            check=True, capture_output=True,
        )
        return origin, workspace

    def _bare_file(self, origin: Path, root: Path, name: str) -> str:
        """从远端重新克隆一份读内容：本机 git 禁止直接读 bare 仓库。"""
        verify = root / f"verify-{uuid.uuid4().hex}"
        subprocess.run(
            ["git", "clone", "--branch", "main", str(origin), str(verify)],
            check=True, capture_output=True,
        )
        return (verify / name).read_text(encoding="utf-8")

    def _remote_branches(self, origin: Path, root: Path) -> list[str]:
        verify = root / f"verify-{uuid.uuid4().hex}"
        subprocess.run(
            ["git", "clone", str(origin), str(verify)],
            check=True, capture_output=True,
        )
        return subprocess.run(
            ["git", "-C", str(verify), "branch", "-r", "--format=%(refname:short)"],
            check=True, capture_output=True, text=True, encoding="utf-8",
        ).stdout.split()

    def test_pushes_the_manifest_straight_to_base_without_opening_a_pr(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            origin, workspace = self._repo(Path(tmp))
            apps = workspace / "upgrade-apps.yml"
            apps.write_text(
                apps.read_text(encoding="utf-8")
                + "  create:\n    app: demo\n    domain: Others\n",
                encoding="utf-8",
            )
            with mock.patch.object(conda_image_fallback, "_api") as api:
                pushed = conda_image_fallback.publish_manifest(
                    workspace=workspace,
                    apps_file=apps,
                    repo="owner/repo",
                    base="main",
                    branch="auto/conda-fallback/1-1",
                    run_url="https://github.com/owner/repo/actions/runs/1",
                )

        self.assertEqual(pushed, ["upgrade-apps.yml"])
        api.assert_not_called()

    def test_commit_lands_on_base_and_is_not_left_on_a_side_branch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            origin, workspace = self._repo(root)
            apps = workspace / "upgrade-apps.yml"
            apps.write_text(
                apps.read_text(encoding="utf-8")
                + "  create:\n    app: demo\n    domain: Others\n",
                encoding="utf-8",
            )
            conda_image_fallback.publish_manifest(
                workspace=workspace,
                apps_file=apps,
                repo="owner/repo",
                base="main",
                branch="auto/conda-fallback/1-1",
            )

            self.assertIn("create:", self._bare_file(origin, root, apps.name))
            self.assertEqual(
                self._remote_branches(origin, root), ["origin/main"]
            )

    def test_no_local_change_pushes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            origin, workspace = self._repo(Path(tmp))
            before = subprocess.run(
                ["git", "-C", str(workspace), "rev-parse", "HEAD"],
                check=True, capture_output=True, text=True, encoding="utf-8",
            ).stdout

            pushed = conda_image_fallback.publish_manifest(
                workspace=workspace,
                apps_file=workspace / "upgrade-apps.yml",
                repo="owner/repo",
                base="main",
                branch="auto/conda-fallback/1-1",
            )
            after = subprocess.run(
                ["git", "-C", str(workspace), "rev-parse", "HEAD"],
                check=True, capture_output=True, text=True, encoding="utf-8",
            ).stdout

        self.assertEqual(pushed, [])
        self.assertEqual(before, after)

    def test_aborts_when_the_pushed_commit_never_reaches_the_remote(self) -> None:
        real_git = conda_image_fallback._git

        def rejecting_push(workspace, *args, check=True):
            if args[:2] == ("push", "origin"):
                return subprocess.CompletedProcess(args, 1, "", "rejected")
            return real_git(workspace, *args, check=check)

        with tempfile.TemporaryDirectory() as tmp:
            _origin, workspace = self._repo(Path(tmp))
            apps = workspace / "upgrade-apps.yml"
            apps.write_text(
                apps.read_text(encoding="utf-8")
                + "  create:\n    app: demo\n    domain: Others\n",
                encoding="utf-8",
            )
            with mock.patch.object(
                conda_image_fallback, "_git", rejecting_push
            ):
                with self.assertRaises(SystemExit):
                    conda_image_fallback.publish_manifest(
                        workspace=workspace,
                        apps_file=apps,
                        repo="owner/repo",
                        base="main",
                        branch="auto/conda-fallback/1-1",
                    )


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
