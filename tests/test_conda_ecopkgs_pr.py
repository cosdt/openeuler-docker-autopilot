"""conda-ecopkgs 升级 PR 的确定性文件改写单测。"""

from __future__ import annotations

import contextlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.harness import conda_ecopkgs_pr  # noqa: E402
from scripts.lib.conda_test_contract import GENERATED_MARKER  # noqa: E402


GOOD_CASES = f"""{GENERATED_MARKER}
cases:
- name: roundtrip
  description: 数据写出后再读回必须一致
  category: functional
  cmd: python3 -c "print('ok')" && echo "${{PKG_VERSION}}"
  timeout: 120
"""


SAMPLE = """24.03-LTS-SP2:
    1.9.4:
        - aarch64
        - x86_64
"""


def _index(*entries: tuple[str, str]) -> dict:
    return {
        "files": [
            {"version": version, "attrs": {"subdir": subdir}, "basename": f"{subdir}/x"}
            for version, subdir in entries
        ]
    }


class UpsertVersionTest(unittest.TestCase):
    def test_appends_missing_os_section(self) -> None:
        updated, changed = conda_ecopkgs_pr.upsert_version(
            SAMPLE,
            os_version="24.03-LTS-SP4",
            version="1.10.0",
            arches=["aarch64", "x86_64"],
        )
        self.assertTrue(changed)
        parsed = yaml.safe_load(updated)
        self.assertEqual(
            parsed["24.03-LTS-SP4"]["1.10.0"], ["aarch64", "x86_64"]
        )
        # 旧段保持原样
        self.assertEqual(parsed["24.03-LTS-SP2"]["1.9.4"], ["aarch64", "x86_64"])

    def test_numeric_looking_version_is_quoted(self) -> None:
        updated, changed = conda_ecopkgs_pr.upsert_version(
            SAMPLE,
            os_version="24.03-LTS-SP4",
            version="4.4",
            arches=["aarch64", "x86_64"],
        )
        self.assertTrue(changed)
        self.assertIn('"4.4":', updated)
        parsed = yaml.safe_load(updated)
        self.assertIn("4.4", parsed["24.03-LTS-SP4"])
        self.assertEqual(
            parsed["24.03-LTS-SP4"]["4.4"], ["aarch64", "x86_64"]
        )

    def test_quoted_existing_version_is_untouched(self) -> None:
        text = '24.03-LTS-SP4:\n    "4.4":\n        - aarch64\n'
        updated, changed = conda_ecopkgs_pr.upsert_version(
            text,
            os_version="24.03-LTS-SP4",
            version="4.4",
            arches=["aarch64"],
        )
        self.assertFalse(changed)
        self.assertEqual(updated, text)

    def test_inserts_before_the_next_section(self) -> None:
        text = (
            "24.03-LTS-SP4:\n"
            "    5.5.3:\n"
            "        - aarch64\n"
            "        - x86_64\n"
            "24.03-LTS-SP1:\n"
            "    5.5.0:\n"
            "        - x86_64\n"
        )
        updated, changed = conda_ecopkgs_pr.upsert_version(
            text,
            os_version="24.03-LTS-SP4",
            version="5.5.4",
            arches=["aarch64", "x86_64"],
        )
        self.assertTrue(changed)
        parsed = yaml.safe_load(updated)
        self.assertEqual(
            list(parsed["24.03-LTS-SP4"]), ["5.5.3", "5.5.4"]
        )
        self.assertEqual(parsed["24.03-LTS-SP1"]["5.5.0"], ["x86_64"])

    def test_existing_version_is_untouched(self) -> None:
        updated, changed = conda_ecopkgs_pr.upsert_version(
            SAMPLE,
            os_version="24.03-LTS-SP2",
            version="1.9.4",
            arches=["aarch64", "x86_64"],
        )
        self.assertFalse(changed)
        self.assertEqual(updated, SAMPLE)

    def test_branch_name_slugifies_the_os(self) -> None:
        branch = conda_ecopkgs_pr.branch_name(
            {
                "package": "benchmark",
                "version": "1.10.0",
                "os_version": "24.03-LTS-SP4",
            }
        )
        self.assertEqual(branch, "auto/upgrade/benchmark-1.10.0-2403ltssp4")


class MissingArtifactsTest(unittest.TestCase):
    def test_version_missing_on_all_arches(self) -> None:
        index = _index(("1.5.4", "linux-64"), ("1.5.4", "linux-aarch64"))
        self.assertEqual(
            conda_ecopkgs_pr.missing_artifacts(
                index, version="1.5.5", arches=["x86_64", "aarch64"]
            ),
            ["x86_64", "aarch64"],
        )

    def test_version_present_on_all_arches(self) -> None:
        index = _index(("1.5.4", "linux-64"), ("1.5.4", "linux-aarch64"))
        self.assertEqual(
            conda_ecopkgs_pr.missing_artifacts(
                index, version="1.5.4", arches=["x86_64", "aarch64"]
            ),
            [],
        )

    def test_partial_arch_is_reported(self) -> None:
        index = _index(("65936", "linux-64"))
        self.assertEqual(
            conda_ecopkgs_pr.missing_artifacts(
                index, version="65936", arches=["x86_64", "aarch64"]
            ),
            ["aarch64"],
        )

    def test_unknown_arch_is_treated_as_missing(self) -> None:
        index = _index(("1.5.4", "linux-64"))
        self.assertEqual(
            conda_ecopkgs_pr.missing_artifacts(
                index, version="1.5.4", arches=["x86_64", "ppc64le"]
            ),
            ["ppc64le"],
        )

    def test_subdir_falls_back_to_basename(self) -> None:
        index = {
            "files": [{"version": "1.5.4", "basename": "linux-aarch64/apptainer.conda"}]
        }
        self.assertEqual(
            conda_ecopkgs_pr.missing_artifacts(
                index, version="1.5.4", arches=["aarch64"]
            ),
            [],
        )


class CasesYamlTest(unittest.TestCase):
    def test_generic_cases_are_valid_yaml(self) -> None:
        parsed = yaml.safe_load(conda_ecopkgs_pr.cases_yaml("unknown-pkg"))
        names = [case["name"] for case in parsed["cases"]]
        self.assertEqual(names, ["installed-version", "package-integrity"])
        for case in parsed["cases"]:
            self.assertTrue(case["cmd"])
            self.assertEqual(case["category"], "functional")
            self.assertIsInstance(case["timeout"], int)

    def test_generated_cmd_uses_declared_package_name(self) -> None:
        parsed = yaml.safe_load(conda_ecopkgs_pr.cases_yaml("expat"))
        self.assertEqual(len(parsed["cases"]), 2)
        self.assertIn("conda-meta/expat-", parsed["cases"][0]["cmd"])


class WritePrTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        package_dir = self.repo / "packages" / "demo"
        package_dir.mkdir(parents=True)
        (package_dir / "package.yml").write_text(
            "name: demo\nchannel: conda-forge\n", encoding="utf-8"
        )
        self.yml_path = package_dir / "supported-versions.yml"
        self.yml_path.write_text("", encoding="utf-8")
        self.cases_path = package_dir / "tests" / "cases.yml"
        self.item = {
            "package": "demo",
            "version": "1.5.4",
            "os_version": "24.03-LTS-SP4",
            "arches": ["x86_64", "aarch64"],
        }

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _agent_writing(self, text: str):
        def _run(**_kwargs):
            path = self.repo / "packages" / "demo" / "tests" / "cases.yml"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            return {
                "success": True,
                "cases_path": "packages/demo/tests/cases.yml",
                "summary": "ok",
            }

        return _run

    def _write(
        self,
        *,
        verify_result: list[str] | None = None,
        cases_only: bool = False,
        item: dict | None = None,
        agent=None,
        fallbacks: list[dict] | None = None,
        run_url: str = "",
    ) -> str:
        with contextlib.ExitStack() as stack:
            git = stack.enter_context(
                mock.patch.object(conda_ecopkgs_pr, "_git")
            )
            verify = stack.enter_context(
                mock.patch.object(
                    conda_ecopkgs_pr,
                    "verify_upstream",
                    return_value=verify_result or [],
                )
            )
            stack.enter_context(
                mock.patch.object(
                    conda_ecopkgs_pr, "find_any_pr_by_head_branch", return_value=None
                )
            )
            create = stack.enter_context(
                mock.patch.object(
                    conda_ecopkgs_pr,
                    "create_pull_request",
                    return_value={"web_url": "https://example/pr/1"},
                )
            )
            if agent is None:
                stack.enter_context(
                    mock.patch.object(
                        conda_ecopkgs_pr.ai_provider, "api_key", return_value=""
                    )
                )
            else:
                stack.enter_context(
                    mock.patch.object(
                        conda_ecopkgs_pr.ai_provider, "api_key", return_value="key"
                    )
                )
                stack.enter_context(
                    mock.patch.dict(os.environ, {"OPENCODE_BIN": "opencode"})
                )
                stack.enter_context(
                    mock.patch.object(
                        conda_ecopkgs_pr, "run_agent", side_effect=agent
                    )
                )
            url = conda_ecopkgs_pr._write_pr(
                repo_dir=self.repo,
                item=item or self.item,
                target_repo="openeuler/conda-ecopkgs",
                base_branch="master",
                fork_repo="fork/conda-ecopkgs",
                push_url="https://token@gitcode.com/fork/conda-ecopkgs.git",
                token="token",
                dry_run=False,
                cases_only=cases_only,
                fallbacks=fallbacks,
                run_url=run_url,
            )
        self.git = git
        self.verify = verify
        self.create = create
        return url

    def _case_names(self) -> list[str]:
        parsed = yaml.safe_load(self.cases_path.read_text(encoding="utf-8"))
        return [case["name"] for case in parsed["cases"]]

    def test_verifies_upstream_and_adds_missing_cases(self) -> None:
        url = self._write()
        self.assertEqual(url, "https://example/pr/1")
        self.verify.assert_called_once_with(
            channel="conda-forge",
            package="demo",
            version="1.5.4",
            arches=["x86_64", "aarch64"],
        )
        self.assertEqual(self._case_names(), ["installed-version", "package-integrity"])
        self.assertEqual(
            self.create.call_args.args[3], "【自动升级】demo 1.5.4"
        )
        body = self.create.call_args.args[4]
        self.assertIn("`conda-forge` 渠道确认", body)
        self.assertIn("tests/cases.yml", body)

    def test_pr_body_links_run_and_drops_generated_footer(self) -> None:
        run_url = "https://github.com/example/autopilot/actions/runs/1"
        self._write(run_url=run_url)
        body = self.create.call_args.args[4]

        self.assertNotIn("自动升级流水线", body)
        self.assertIn("流水线运行记录", body)
        self.assertIn(run_url, body)

    def test_pr_body_without_run_url_has_no_run_link(self) -> None:
        self._write()
        body = self.create.call_args.args[4]

        self.assertNotIn("流水线运行记录", body)

    def test_agent_generated_cases_replace_the_baseline(self) -> None:
        self._write(agent=self._agent_writing(GOOD_CASES))
        self.assertEqual(self._case_names(), ["roundtrip"])
        body = self.create.call_args.args[4]
        self.assertIn("由 Agent", body)

    def test_agent_failure_falls_back_to_baseline_cases(self) -> None:
        def _boom(**_kwargs):
            raise RuntimeError("agent timeout")

        url = self._write(agent=_boom)
        self.assertEqual(url, "https://example/pr/1")
        self.assertEqual(self._case_names(), ["installed-version", "package-integrity"])
        self.assertIn("生成失败时回退", self.create.call_args.args[4])

    def test_invalid_agent_output_falls_back_to_baseline_cases(self) -> None:
        broken = GOOD_CASES.replace(GENERATED_MARKER + "\n", "")
        self._write(agent=self._agent_writing(broken))
        self.assertEqual(self._case_names(), ["installed-version", "package-integrity"])

    def test_human_maintained_cases_are_not_overwritten(self) -> None:
        self.yml_path.write_text(
            "24.03-LTS-SP4:\n    1.5.4:\n        - x86_64\n        - aarch64\n",
            encoding="utf-8",
        )
        self.cases_path.parent.mkdir(parents=True)
        manual = "cases:\n- name: manual\n  description: x\n  category: functional\n  cmd: echo hi\n  timeout: 60\n"
        self.cases_path.write_text(manual, encoding="utf-8")

        url = self._write()

        self.assertEqual(url, "")
        self.assertEqual(self.cases_path.read_text(encoding="utf-8"), manual)
        self.git.assert_not_called()

    def test_upstream_missing_still_opens_cases_pr(self) -> None:
        original = self.yml_path.read_text(encoding="utf-8")
        url = self._write(verify_result=["aarch64"])

        self.assertEqual(url, "https://example/pr/1")
        self.assertEqual(self.yml_path.read_text(encoding="utf-8"), original)
        title = self.create.call_args.args[3]
        self.assertEqual(title, "【自动升级】demo 功能测试")
        body = self.create.call_args.args[4]
        self.assertIn("本次未登记版本", body)
        self.assertIn("aarch64", body)

    def test_missing_channel_artifact_records_docker_fallback(self) -> None:
        # 已有手工用例时不会建 cases PR，但缺产物仍要记录为 docker 回退项。
        self.cases_path.parent.mkdir(parents=True)
        self.cases_path.write_text(
            "cases:\n- name: manual\n  description: x\n"
            "  category: functional\n  cmd: echo hi\n  timeout: 60\n",
            encoding="utf-8",
        )
        fallbacks: list[dict] = []
        url = self._write(
            verify_result=["aarch64"],
            fallbacks=fallbacks,
            item={
                **self.item,
                "name": "Demo",
                "source_url": "https://github.com/example/demo",
            },
        )

        self.assertEqual(url, "")
        self.assertEqual(len(fallbacks), 1)
        fallback = fallbacks[0]
        self.assertEqual(fallback["name"], "Demo")
        self.assertEqual(fallback["package"], "demo")
        self.assertEqual(fallback["version"], "1.5.4")
        self.assertEqual(fallback["os_version"], "24.03-LTS-SP4")
        self.assertEqual(fallback["missing"], ["aarch64"])
        self.assertEqual(fallback["channel"], "conda-forge")
        self.assertEqual(
            fallback["source_url"], "https://github.com/example/demo"
        )
        self.assertEqual(fallback["docker"], {})

    def test_adds_tests_only_when_version_already_registered(self) -> None:
        self.yml_path.write_text(
            "24.03-LTS-SP4:\n    1.5.4:\n        - x86_64\n        - aarch64\n",
            encoding="utf-8",
        )
        url = self._write()
        self.assertEqual(url, "https://example/pr/1")
        self.verify.assert_not_called()
        self.assertTrue(self.cases_path.is_file())
        self.assertEqual(
            self.create.call_args.args[3], "【自动升级】demo 功能测试"
        )

    def test_cases_only_leaves_supported_versions_untouched(self) -> None:
        original = "24.03-LTS-SP4:\n    1.5.4:\n        - x86_64\n"
        self.yml_path.write_text(original, encoding="utf-8")

        url = self._write(
            cases_only=True,
            item={"package": "demo", "os_version": "24.03-LTS-SP4"},
        )

        self.assertEqual(url, "https://example/pr/1")
        self.assertEqual(self.yml_path.read_text(encoding="utf-8"), original)
        self.verify.assert_not_called()
        added = [
            Path(call.args[2])
            for call in self.git.call_args_list
            if len(call.args) > 2 and call.args[1] == "add"
        ]
        self.assertEqual(added, [Path("packages/demo/tests/cases.yml")])
        self.assertTrue(
            any(
                "auto/tests/demo" in call.args
                for call in self.git.call_args_list
                if call.args[1] == "checkout"
            )
        )


class PrereleasePruneTest(unittest.TestCase):
    SECTION = (
        "24.03-LTS-SP4:\n"
        "    3.15.0rc2:\n"
        "        - aarch64\n"
        "        - x86_64\n"
        "    3.15.1:\n"
        "        - aarch64\n"
        "    3.15.2:\n"
        "        - aarch64\n"
        "24.03-LTS-SP2:\n"
        "    3.14.0rc1:\n"
        "        - aarch64\n"
    )

    def test_prerelease_core_strips_the_marker(self) -> None:
        self.assertEqual(conda_ecopkgs_pr.prerelease_core("3.15.0rc2"), "3.15.0")
        self.assertEqual(conda_ecopkgs_pr.prerelease_core("4.10.0rc2"), "4.10.0")
        self.assertEqual(conda_ecopkgs_pr.prerelease_core("1.0.0-alpha1"), "1.0.0")
        self.assertEqual(conda_ecopkgs_pr.prerelease_core("3.15.2"), "")

    def test_removes_rc_superseded_by_a_release_in_the_same_section(self) -> None:
        text, removed = conda_ecopkgs_pr.remove_superseded_prereleases(
            self.SECTION, os_version="24.03-LTS-SP4"
        )

        self.assertEqual(removed, ["3.15.0rc2"])
        parsed = yaml.safe_load(text)
        self.assertEqual(list(parsed["24.03-LTS-SP4"]), ["3.15.1", "3.15.2"])
        # 别的 OS 段没有正式版，rc 记录必须保留
        self.assertEqual(list(parsed["24.03-LTS-SP2"]), ["3.14.0rc1"])

    def test_pruning_is_idempotent(self) -> None:
        once, _ = conda_ecopkgs_pr.remove_superseded_prereleases(
            self.SECTION, os_version="24.03-LTS-SP4"
        )
        twice, removed = conda_ecopkgs_pr.remove_superseded_prereleases(
            once, os_version="24.03-LTS-SP4"
        )

        self.assertEqual(twice, once)
        self.assertEqual(removed, [])

    def test_keeps_rc_when_it_is_the_only_version(self) -> None:
        text = "24.03-LTS-SP4:\n    3.15.0rc2:\n        - aarch64\n"
        updated, removed = conda_ecopkgs_pr.remove_superseded_prereleases(
            text, os_version="24.03-LTS-SP4"
        )

        self.assertEqual(updated, text)
        self.assertEqual(removed, [])

    def test_cases_only_prunes_the_rc_that_blocks_verification(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            package_dir = repo / "packages" / "demo"
            package_dir.mkdir(parents=True)
            (package_dir / "package.yml").write_text(
                "name: demo\nchannel: conda-forge\n", encoding="utf-8"
            )
            yml_path = package_dir / "supported-versions.yml"
            yml_path.write_text(self.SECTION, encoding="utf-8")

            with contextlib.ExitStack() as stack:
                stack.enter_context(
                    mock.patch.object(conda_ecopkgs_pr, "_git")
                )
                verify = stack.enter_context(
                    mock.patch.object(conda_ecopkgs_pr, "verify_upstream")
                )
                stack.enter_context(
                    mock.patch.object(
                        conda_ecopkgs_pr,
                        "find_any_pr_by_head_branch",
                        return_value=None,
                    )
                )
                create = stack.enter_context(
                    mock.patch.object(
                        conda_ecopkgs_pr,
                        "create_pull_request",
                        return_value={"web_url": "https://example/pr/2"},
                    )
                )
                stack.enter_context(
                    mock.patch.object(
                        conda_ecopkgs_pr.ai_provider, "api_key", return_value=""
                    )
                )
                url = conda_ecopkgs_pr._write_pr(
                    repo_dir=repo,
                    item={"package": "demo", "os_version": "24.03-LTS-SP4"},
                    target_repo="openeuler/conda-ecopkgs",
                    base_branch="master",
                    fork_repo="fork/conda-ecopkgs",
                    push_url="https://token@gitcode.com/fork/conda-ecopkgs.git",
                    token="token",
                    dry_run=False,
                    cases_only=True,
                )

            self.assertEqual(url, "https://example/pr/2")
            verify.assert_not_called()
            parsed = yaml.safe_load(yml_path.read_text(encoding="utf-8"))
            self.assertEqual(list(parsed["24.03-LTS-SP4"]), ["3.15.1", "3.15.2"])
            body = create.call_args.args[4]
            self.assertIn("3.15.0rc2", body)


class RunCasesOnlyTest(unittest.TestCase):
    def _run(self, items: list[dict], *, cases_only: bool) -> int:
        with mock.patch.object(
            conda_ecopkgs_pr, "_write_pr", return_value=""
        ) as write:
            code = conda_ecopkgs_pr.run(
                repo_dir=Path("repo"),
                items=items,
                target_repo="openeuler/conda-ecopkgs",
                base_branch="master",
                fork_repo="fork/conda-ecopkgs",
                token="token",
                cases_only=cases_only,
            )
        self.write = write
        return code

    def test_cases_only_items_need_no_version_or_arches(self) -> None:
        code = self._run(
            [{"package": "demo", "os_version": "24.03-LTS-SP4"}], cases_only=True
        )
        self.assertEqual(code, 0)
        self.write.assert_called_once()

    def test_upgrade_items_still_require_version(self) -> None:
        with self.assertRaises(SystemExit):
            self._run([{"package": "demo", "os_version": "24.03-LTS-SP4"}], cases_only=False)


class RunFallbackOutputTest(unittest.TestCase):
    def test_writes_collected_fallbacks_to_json(self) -> None:
        def _write(**kwargs):
            kwargs["fallbacks"].append(
                {
                    "name": "Demo",
                    "package": "demo",
                    "version": "1.5.4",
                    "os_version": "24.03-LTS-SP4",
                }
            )
            return ""

        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "fallbacks.json"
            with mock.patch.object(
                conda_ecopkgs_pr, "_write_pr", side_effect=_write
            ):
                code = conda_ecopkgs_pr.run(
                    repo_dir=Path("repo"),
                    items=[
                        {
                            "package": "demo",
                            "version": "1.5.4",
                            "os_version": "24.03-LTS-SP4",
                            "arches": ["x86_64", "aarch64"],
                        }
                    ],
                    target_repo="openeuler/conda-ecopkgs",
                    base_branch="master",
                    fork_repo="fork/conda-ecopkgs",
                    token="token",
                    fallback_out=output,
                )
            self.assertEqual(code, 0)
            self.assertEqual(
                json.loads(output.read_text(encoding="utf-8")),
                [
                    {
                        "name": "Demo",
                        "package": "demo",
                        "version": "1.5.4",
                        "os_version": "24.03-LTS-SP4",
                    }
                ],
            )


if __name__ == "__main__":
    unittest.main()
