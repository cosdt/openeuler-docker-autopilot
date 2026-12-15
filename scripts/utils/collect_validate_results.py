#!/usr/bin/env python3
"""把本轮 docker 任务的双架构校验结果整理成 Issue 评论摘要行。

只关心两件事：每个应用 ``Validate x86_64`` / ``Validate aarch64`` job 跑了多久，
以及测试用例有没有通过。耗时取 job 的 started_at → completed_at（与运行页面
显示一致）；结果先看 validate step 的结论，只有它失败时才读该 job 日志，
区分是 runtime_test（测试用例）还是 native_build（构建）失败。

升级、修复、审计三条 docker 链路都调用 ``_upgrade_app.yml`` / ``_audit_app.yml``，
job 名会渲染成 ``<父 job 名> / Validate <arch>``，因此这里按父 job 名归类。

只用标准库：finalize job 跑在 system python 上，不保证装了 requirements.txt。
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from datetime import datetime
from pathlib import Path

if __package__ in (None, ""):
    # 直接以脚本方式执行时，仓库根目录不在 sys.path，复用日志下载逻辑要先补上。
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.utils.collect_failed_logs import (  # noqa: E402
    download_job_log,
    list_jobs,
)

_ARCHITECTURES = ("x86_64", "aarch64")
# 评论里最多列这么多个 docker 应用，避免摘要过长。
_MAX_APPS = 20

_VALIDATE_JOB_RE = re.compile(
    r"^(?P<parent>.+?)\s*/\s*Validate\s+(?P<arch>x86_64|aarch64)$"
)
_PARENT_SUFFIX_RE = re.compile(r"\s*\(from run \d+\)$")
# 父 job 名 → 中文归类。``Auto repair`` 必须先于 ``Repair`` 判断。
_KIND_MARKERS = (
    ("Auto repair ", "修复"),
    ("Repair ", "修复"),
    ("Upgrade ", "升级"),
    ("Audit and fix ", "审计"),
)
# 校验失败时，日志里 ``FAIL <stage>`` 的 stage → 给人看的结论。
_FAILURE_STAGES = (
    ("runtime_test", "测试用例失败"),
    ("test_contract", "测试用例契约不成立"),
    ("native_build", "构建失败"),
    ("os_identity", "OS 版本校验失败"),
)


def _parse_time(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def _format_duration(seconds: float) -> str:
    total = int(round(seconds))
    if total >= 3600:
        return f"{total // 3600}h{(total % 3600) // 60:02d}m"
    if total >= 60:
        return f"{total // 60}m{total % 60:02d}s"
    return f"{total}s"


def _duration(job: dict) -> str:
    started = _parse_time(job.get("started_at"))
    completed = _parse_time(job.get("completed_at"))
    if started is None or completed is None:
        return ""
    return _format_duration((completed - started).total_seconds())


def _kind_and_app(parent: str) -> tuple[str, str]:
    for marker, label in _KIND_MARKERS:
        if parent.startswith(marker):
            return label, parent[len(marker) :].strip()
    return "", parent


def parse_validate_job(job: dict) -> dict[str, str] | None:
    """把一个 ``... / Validate <arch>`` job 拆成应用、链路和架构。"""
    match = _VALIDATE_JOB_RE.match(str(job.get("name") or ""))
    if match is None:
        return None
    parent = _PARENT_SUFFIX_RE.sub("", match.group("parent").strip())
    kind, app = _kind_and_app(parent)
    if not app:
        return None
    return {"app": app, "kind": kind, "arch": match.group("arch")}


def _step_conclusion(job: dict, arch: str) -> str:
    wanted = f"Validate natively ({arch})"
    for step in job.get("steps") or []:
        if str(step.get("name") or "") == wanted:
            return str(step.get("conclusion") or "")
    return ""


def _failure_label(job: dict, log_fetcher) -> str:
    log = ""
    if log_fetcher is not None:
        try:
            log = log_fetcher(job.get("id"))
        except Exception:  # noqa: BLE001 - 取不到日志就退化成笼统结论
            log = ""
    for stage, label in _FAILURE_STAGES:
        if f"FAIL {stage}" in log:
            return label
    return "校验失败"


def arch_result(job: dict, arch: str, log_fetcher=None) -> str:
    """单个架构的结论：测试用例通过 / 测试用例失败 / 构建失败 …"""
    status = str(job.get("status") or "")
    conclusion = str(job.get("conclusion") or "")
    if conclusion == "skipped":
        return "未执行"
    if status != "completed" or not conclusion:
        return "未完成"
    if conclusion == "success":
        return "测试用例通过"
    if conclusion == "cancelled":
        return "已取消"
    if _step_conclusion(job, arch) == "success":
        # 校验本身跑通了，失败发生在上传证据等后续步骤。
        return "测试用例通过（后续步骤失败）"
    return _failure_label(job, log_fetcher)


def render_lines(jobs: list[dict], log_fetcher=None) -> list[str]:
    """把 job 列表渲染成 markdown 摘要行（每个应用一行）。"""
    grouped: dict[tuple[str, str], dict[str, dict]] = {}
    for job in jobs:
        parsed = parse_validate_job(job)
        if parsed is None:
            continue
        key = (parsed["app"], parsed["kind"])
        grouped.setdefault(key, {})[parsed["arch"]] = job

    lines: list[str] = []
    for (app, kind), by_arch in sorted(grouped.items()):
        parts: list[str] = []
        for arch in _ARCHITECTURES:
            job = by_arch.get(arch)
            if job is None:
                continue
            duration = "" if job.get("conclusion") == "skipped" else _duration(job)
            piece = f"{arch} 校验"
            if duration:
                piece += f" {duration}"
            piece += f"，{arch_result(job, arch, log_fetcher)}"
            parts.append(piece)
        if not parts:
            continue
        prefix = f"`{app}`（{kind}）" if kind else f"`{app}`"
        lines.append(f"- {prefix}：{'；'.join(parts)}")

    if len(lines) > _MAX_APPS:
        hidden = len(lines) - _MAX_APPS
        lines = lines[:_MAX_APPS] + [f"- 其余 {hidden} 个 docker 任务结果已省略"]
    return lines


def collect(repo: str, run_id: str, token: str) -> str:
    jobs = list_jobs(repo, run_id, token)
    return "\n".join(
        render_lines(
            jobs,
            log_fetcher=lambda job_id: download_job_log(repo, job_id, token),
        )
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--run-id", default=os.environ.get("GITHUB_RUN_ID", ""))
    parser.add_argument("--token", default=os.environ.get("GITHUB_TOKEN", ""))
    parser.add_argument("--output", required=True, help="写入摘要行的 markdown 文件")
    args = parser.parse_args(argv)

    if not args.repo or not args.run_id:
        raise SystemExit("repo and run-id are required")
    if not args.token:
        raise SystemExit("token is required")

    text = collect(args.repo, args.run_id, args.token)
    Path(args.output).write_text(
        text + "\n" if text else "", encoding="utf-8"
    )
    print(f"collected {len(text.splitlines())} lines into {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
