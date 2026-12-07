#!/usr/bin/env python3
"""拉取已发布镜像并运行 ``tests/test.sh``。

审计链路在「Dockerfile 没有问题」时不再重放/构建，而是直接验证目标仓
已发布的多架构镜像：按 ``openeuler/<app>:<version>-<oe tag>`` 拉取镜像，
在容器里执行目标仓分支上的功能测试。报告写成 JSON，便于 workflow 断言与
Issue 回帖复用。

输入: --task-spec（审计产出的 task-spec.json）、--workspace（目标仓分支）、
      --architecture（x86_64 / aarch64）、--run-id、--report
环境: 无（Docker 由 runner 提供）
输出: 退出码 0 表示测试通过；1 表示拉取或测试失败
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
sys.path.insert(0, PROJECT_ROOT)

from scripts.lib import native_validation  # noqa: E402
from scripts.lib.stage_common import log_stage  # noqa: E402
from scripts.lib.task_spec import TaskSpec, _os_tag  # noqa: E402

_PLATFORMS = {"x86_64": "linux/amd64", "aarch64": "linux/arm64"}
_RUN_ID_RE = native_validation._RUN_ID_RE


def image_reference(task: TaskSpec, override: str = "") -> str:
    """已发布镜像引用；默认 ``openeuler/<app>:<version>-<oe tag>``。"""
    value = (override or "").strip()
    if value:
        return value
    return f"openeuler/{task.app}:{task.version}-{_os_tag(task.os_version)}"


def _write_report(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def run(
    *,
    task: TaskSpec,
    workspace: Path,
    architecture: str,
    run_id: str,
    report_path: Path,
    image: str = "",
    runner=native_validation._default_runner,
) -> dict:
    """拉取镜像并执行 test.sh；返回报告字典。"""
    if architecture not in _PLATFORMS:
        raise ValueError(
            "architecture must be the native runner name x86_64 or aarch64"
        )
    if not _RUN_ID_RE.fullmatch(str(run_id)):
        raise ValueError("run_id must be a positive integer")
    workspace = Path(workspace).resolve()
    app_root = workspace / (task.mdu_path or f"{task.domain}/{task.app}")
    tests_root = app_root / "tests"
    test_path = tests_root / "test.sh"
    if not test_path.is_file():
        raise ValueError(f"tests/test.sh is missing: {test_path}")

    image_ref = image_reference(task, image)
    platform = _PLATFORMS[architecture]
    slug = architecture.replace("_", "-")
    resource = native_validation._docker_slug(task.image_name or task.app)
    prefix = f"oe-published-{run_id}-{resource}-{slug}"
    container = f"{prefix}-runtime"
    test_container = f"{prefix}-runtime-test"
    waiter = Path(__file__).resolve().parent / "wait_ready.sh"
    report: dict = {
        "status": "failed",
        "architecture": architecture,
        "image": image_ref,
        "tests": str(tests_root.relative_to(workspace)),
        "run_id": str(run_id),
    }
    started = time.monotonic()
    log_stage(f"published:{architecture}", f"START pull {image_ref}")
    try:
        native_validation._run(
            runner,
            [
                "docker",
                "pull",
                "--platform",
                platform,
                image_ref,
            ],
            cwd=workspace,
            timeout=1800,
        )
        inspected = native_validation._run(
            runner,
            [
                "docker",
                "image",
                "inspect",
                "--format",
                "{{.Id}}",
                image_ref,
            ],
            cwd=workspace,
        )
        image_id = str(inspected.stdout or "").strip()
        log_stage(f"published:{architecture}", f"PASS pull image_id={image_id}")
        outcome = native_validation._run_runtime_test(
            runner,
            workspace=workspace,
            image_id=image_id,
            tests_root=tests_root,
            version=task.version,
            container=container,
            test_container=test_container,
            run_id=str(run_id),
            waiter=waiter,
            wait_timeout=120,
            target_os_version=task.os_version,
            architecture=architecture,
        )
        report.update(
            {
                "status": "passed",
                "image_id": image_id,
                "outcome": outcome,
            }
        )
        log_stage(f"published:{architecture}", "PASS runtime test")
    except native_validation.NativeValidationError as error:
        report.update(
            {
                "status": "failed",
                "error": str(error),
                "details": error.details,
            }
        )
        log_stage(f"published:{architecture}", f"FAIL {error}")
    finally:
        for name in (container, test_container):
            native_validation._run(
                runner,
                ["docker", "rm", "--force", name],
                cwd=workspace,
                timeout=300,
                check=False,
            )
        report["duration_seconds"] = round(time.monotonic() - started, 3)
        _write_report(Path(report_path), report)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task-spec", required=True, type=Path)
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument(
        "--architecture", required=True, choices=sorted(_PLATFORMS)
    )
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--image", default="", help="覆盖默认镜像引用")
    args = parser.parse_args(argv)

    task = TaskSpec.from_json(
        Path(args.task_spec).read_text(encoding="utf-8")
    )
    report = run(
        task=task,
        workspace=args.workspace,
        architecture=args.architecture,
        run_id=str(args.run_id),
        report_path=args.report,
        image=args.image,
    )
    print(json.dumps({"status": report.get("status")}, ensure_ascii=False))
    return 0 if report.get("status") == "passed" else 1


if __name__ == "__main__":
    sys.exit(main())
