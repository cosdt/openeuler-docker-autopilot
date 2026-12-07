from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.harness import validate_published_image as vpi  # noqa: E402
from scripts.lib.task_spec import TaskSpec  # noqa: E402

_TASK = TaskSpec(
    app="slurm",
    version="26.05.6.1",
    os_version="24.03-lts-sp4",
    domain="Others",
    source_url="https://github.com/SchedMD/slurm",
)


def _workspace(root: Path) -> Path:
    repo = root / "target"
    tests = repo / "Others" / "slurm" / "tests"
    tests.mkdir(parents=True)
    (tests / "test.sh").write_text("#!/bin/bash\n", encoding="utf-8")
    return repo


class ImageReferenceTest(unittest.TestCase):
    def test_default_reference_uses_version_and_oe_tag(self) -> None:
        self.assertEqual(
            vpi.image_reference(_TASK),
            "openeuler/slurm:26.05.6.1-oe2403sp4",
        )

    def test_override_reference(self) -> None:
        self.assertEqual(
            vpi.image_reference(_TASK, "example/slurm:test"),
            "example/slurm:test",
        )


class RunTest(unittest.TestCase):
    def test_pull_and_run_tests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = _workspace(root)
            report_path = root / "evidence" / "x86_64.json"
            commands: list[list[str]] = []

            def fake_run(
                runner,
                command,
                *,
                cwd,
                env=None,
                timeout=300,
                check=True,
            ):
                commands.append(list(command))
                return subprocess.CompletedProcess(
                    command, 0, stdout="sha256:abc\n", stderr=""
                )

            with (
                mock.patch.object(
                    vpi.native_validation, "_run", side_effect=fake_run
                ),
                mock.patch.object(
                    vpi.native_validation,
                    "_run_runtime_test",
                    return_value={"carrier": "default"},
                ) as runtime_test,
            ):
                result = vpi.run(
                    task=_TASK,
                    workspace=repo,
                    architecture="x86_64",
                    run_id="12345",
                    report_path=report_path,
                    runner=lambda *args: None,
                )

            self.assertEqual(result["status"], "passed")
            self.assertEqual(
                result["image"], "openeuler/slurm:26.05.6.1-oe2403sp4"
            )
            self.assertIn(
                [
                    "docker",
                    "pull",
                    "--platform",
                    "linux/amd64",
                    "openeuler/slurm:26.05.6.1-oe2403sp4",
                ],
                commands,
            )
            self.assertEqual(runtime_test.call_args.kwargs["version"], "26.05.6.1")
            on_disk = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(on_disk["status"], "passed")

    def test_pull_failure_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            repo = _workspace(root)
            report_path = root / "x86_64.json"

            def fake_run(
                runner,
                command,
                *,
                cwd,
                env=None,
                timeout=300,
                check=True,
            ):
                if command[:2] == ["docker", "pull"]:
                    raise vpi.native_validation.NativeValidationError(
                        "pull failed",
                        details={"command": command},
                    )
                return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

            with mock.patch.object(
                vpi.native_validation, "_run", side_effect=fake_run
            ):
                result = vpi.run(
                    task=_TASK,
                    workspace=repo,
                    architecture="aarch64",
                    run_id="12345",
                    report_path=report_path,
                    runner=lambda *args: None,
                )

            self.assertEqual(result["status"], "failed")
            self.assertIn("pull failed", result["error"])
            on_disk = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(on_disk["status"], "failed")


if __name__ == "__main__":
    unittest.main()
