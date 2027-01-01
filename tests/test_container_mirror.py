"""Tests for runtime container yum mirror probing/rewriting."""

from __future__ import annotations

import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from scripts.lib import container_mirror as mirror
from scripts.harness import upgrade_apply


class MirrorProbeTest(unittest.TestCase):
    def test_repo_dir_name_normalizes_task_os_version(self) -> None:
        self.assertEqual(
            mirror.repo_dir_name("24.03-lts-sp5"), "openEuler-24.03-LTS-SP5"
        )
        self.assertEqual(
            mirror.repo_dir_name("openEuler-22.03-lts-sp3"),
            "openEuler-22.03-LTS-SP3",
        )
        self.assertEqual(
            mirror.mirror_repomd_url(
                "https://mirror.example/", "24.03-lts-sp5", "aarch64"
            ),
            "https://mirror.example/openEuler-24.03-LTS-SP5/OS/aarch64/"
            "repodata/repomd.xml",
        )

    def test_probe_mirrors_ranks_fastest_usable_first(self) -> None:
        probes = {
            "https://slow.example": mirror.MirrorProbe(
                "https://slow.example", True, 200, speed=20_000.0, bytes_read=100
            ),
            "https://fast.example": mirror.MirrorProbe(
                "https://fast.example", True, 200, speed=2_000_000.0, bytes_read=100
            ),
            "https://missing.example": mirror.MirrorProbe(
                "https://missing.example", False, 404, error="HTTP 404"
            ),
        }

        def fake_probe(root: str, *args, **kwargs) -> mirror.MirrorProbe:
            return probes[root]

        with mock.patch.object(mirror, "_probe_mirror", side_effect=fake_probe):
            ranked = mirror.probe_mirrors(
                "24.03-lts-sp5",
                "aarch64",
                roots=tuple(probes),
            )

        self.assertEqual(
            [probe.root for probe in ranked],
            [
                "https://fast.example",
                "https://slow.example",
                "https://missing.example",
            ],
        )
        best = mirror.select_best(ranked)
        self.assertIsNotNone(best)
        assert best is not None
        self.assertEqual(best.root, "https://fast.example")

    def test_select_best_handles_all_failures(self) -> None:
        self.assertEqual(
            mirror.select_best(
                [mirror.MirrorProbe("https://bad.example", False, 404)]
            ),
            None,
        )

    def test_resolve_mirror_root_caches_successful_probe(self) -> None:
        mirror.clear_probe_cache()
        calls = []

        def fake_probe(*args, **kwargs):
            calls.append((args, kwargs))
            return [
                mirror.MirrorProbe(
                    "https://fast.example",
                    True,
                    200,
                    speed=1_000_000.0,
                    bytes_read=100,
                )
            ]

        with mock.patch.object(mirror, "probe_mirrors", side_effect=fake_probe):
            first = mirror.resolve_mirror_root("24.03-lts-sp5", "aarch64")
            second = mirror.resolve_mirror_root("24.03-lts-sp5", "aarch64")
        self.assertEqual(first, "https://fast.example")
        self.assertEqual(second, "https://fast.example")
        self.assertEqual(len(calls), 1)
        mirror.clear_probe_cache()

    def test_inject_mirror_into_multistage_dockerfile_only_replaces_real_stages(
        self,
    ) -> None:
        original = (
            "FROM openeuler/openeuler:24.03-lts-sp5 AS builder\n"
            "RUN dnf install -y curl\n"
            "FROM scratch\n"
            "COPY --from=builder /x /x\n"
        )
        injected = mirror.inject_mirror_into_dockerfile(
            original, "https://fast.example/openeuler"
        )
        self.assertEqual(injected.count(mirror.DOCKERFILE_MIRROR_MARKER), 1)
        self.assertIn(
            "s#https?://repo\\.openeuler\\.org/#"
            "https://fast.example/openeuler/#g",
            injected,
        )
        self.assertIn("RUN dnf install -y curl", injected)
        self.assertEqual(
            mirror.inject_mirror_into_dockerfile(injected, "https://other.example"),
            injected,
        )

    def test_primary_href_is_read_from_namespaced_repomd(self) -> None:
        repomd = b"""<?xml version="1.0"?>
        <repomd xmlns="http://linux.du.org/metadata/repomd/1.0">
          <data type="primary">
            <location href="repodata/abc-primary.xml.zst"/>
          </data>
        </repomd>"""
        self.assertEqual(
            mirror._primary_href(repomd), "repodata/abc-primary.xml.zst"
        )
        self.assertEqual(
            mirror.primary_metadata_url(
                "https://mirror.example/openEuler-24.03-LTS-SP5/OS/aarch64/"
                "repodata/repomd.xml",
                "repodata/abc-primary.xml.zst",
            ),
            "https://mirror.example/openEuler-24.03-LTS-SP5/OS/aarch64/"
            "repodata/abc-primary.xml.zst",
        )

    def test_required_repos_cover_everything_epol_and_update(self) -> None:
        self.assertIn("everything", mirror.PROBE_REQUIRED_REPOS)
        self.assertIn("EPOL/main", mirror.PROBE_REQUIRED_REPOS)
        self.assertIn("update", mirror.PROBE_REQUIRED_REPOS)


class ContainerRewriteTest(unittest.TestCase):
    def test_rewrite_script_replaces_candidate_roots_and_disables_metalink(
        self,
    ) -> None:
        script = mirror.build_repo_rewrite_script(
            "https://fast.example/openeuler"
        )
        self.assertIn(
            "s#https?://repo\\.openeuler\\.org/#https://fast.example/openeuler/#g",
            script,
        )
        self.assertIn(
            "s#https?://dl\\-cdn\\.openeuler\\.openatom\\.cn/#"
            "https://fast.example/openeuler/#g",
            script,
        )
        self.assertIn("s/^metalink=/# metalink=/", script)
        self.assertIn("/etc/yum.repos.d/*.repo", script)
        self.assertIn('"$f.autopilot.bak"', script)

    def test_list_matching_containers_limits_to_job_and_stages(self) -> None:
        fake = SimpleNamespace(
            returncode=0,
            stdout=(
                "job\njob-stage0\njob-stage1\njob-builder\n"
                "other-job\njob-extra\n"
            ),
            stderr="",
        )

        def runner(*args, **kwargs):
            return fake

        names = mirror.list_matching_containers("job", runner=runner)
        self.assertEqual(
            names, ["job", "job-stage0", "job-stage1", "job-builder"]
        )

    def test_rewrite_containers_executes_script_in_each_container(self) -> None:
        calls: list[list[str]] = []

        def runner(cmd, **kwargs):
            calls.append(list(cmd))
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        switched, errors = mirror.rewrite_containers(
            ["job", "job-stage0"],
            "https://fast.example/openeuler",
            runner=runner,
        )
        self.assertEqual(switched, ["job", "job-stage0"])
        self.assertEqual(errors, {})
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0][:5], ["docker", "exec", "-i", "job", "sh"])
        self.assertEqual(calls[0][-1], "-s")
        self.assertEqual(calls[1][3], "job-stage0")

    def test_prompt_tells_agent_to_run_runtime_mirror_switch(self) -> None:
        section = upgrade_apply.container_verification_section(
            staging=Path("/tmp/context"),
            container="oe-phase1-replay-agentenv-1",
            output_dockerfile=Path("/tmp/final-Dockerfile"),
            build_log=Path("/tmp/build-log.md"),
            arch="aarch64",
            mode="replay",
            os_version="24.03-lts-sp5",
        )
        self.assertIn("switch_container_mirror.py", section)
        self.assertIn("--os-version 24.03-lts-sp5", section)
        self.assertIn("--arch aarch64", section)
        self.assertIn("oe-phase1-replay-agentenv-1", section)


if __name__ == "__main__":
    unittest.main()
