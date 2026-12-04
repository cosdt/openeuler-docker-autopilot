#!/usr/bin/env python3
"""场景四批量入口：按 apps 列表分批、并发补 tests/test.sh。

每个应用先复用 ``testgen_scan.resolve_item`` 定位最新镜像目录，再复用
``testgen_generate.run_generate`` 生成脚本、静态校验并开跨仓 PR。目标仓 CI
已能直接拉取最新版本镜像执行 tests/test.sh，因此这里只提交脚本，不再改动
Dockerfile。

分批与并发：

- ``--batch-size``（默认 6）把列表切批，批与批之间串行；
- ``--concurrency``（默认 4）控制同一批内的并发度；
- 每个应用在独立 git worktree 里生成，避免并发写同一工作树；
- ``--batch-index`` 只跑指定批次（留空跑全部）。

目标仓里已有 test.sh、或已有同 head open PR 的应用直接跳过。

输入: --apps '<json>' / --apps-file（["app"] 或 [{"app": "...", "domain": "..."}]）
环境: GITCODE_TOKEN, GITCODE_FORK_REPO, AI_API_KEY/DEEPSEEK_API_KEY, OPENCODE_BIN
输出: 每批打印交付/跳过/失败清单；有失败时退出码 1
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
sys.path.insert(0, PROJECT_ROOT)

from scripts.harness import testgen_generate, testgen_scan  # noqa: E402
from scripts.lib.ci_gitcode_api import find_any_pr_by_head_branch  # noqa: E402
from scripts.lib.stage_common import log_stage  # noqa: E402

DEFAULT_BATCH_SIZE = 6
DEFAULT_CONCURRENCY = 4
DEFAULT_APP_TIMEOUT = 900


def _env(name: str, default: str = "") -> str:
    return (os.environ.get(name) or default).strip()


def normalize_apps(payload: str | list) -> list[dict]:
    """把字符串或对象列表归一为 ``{"app", "domain"}`` 并保序去重。"""
    data = json.loads(payload) if isinstance(payload, str) else payload
    if not isinstance(data, list):
        raise SystemExit("--apps 需要 JSON 数组")
    items: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for entry in data:
        if isinstance(entry, str):
            text = entry.strip()
            if not text:
                continue
            if "/" in text:
                domain, app = text.split("/", 1)
                parsed = {"app": app.strip(), "domain": domain.strip()}
            else:
                parsed = {"app": text, "domain": ""}
        elif isinstance(entry, dict):
            app = str(entry.get("app") or entry.get("name") or "").strip()
            if not app:
                continue
            parsed = {
                "app": app,
                "domain": str(entry.get("domain") or "").strip(),
            }
        else:
            raise SystemExit(f"无法解析的应用项: {entry!r}")
        key = (parsed["domain"].lower(), parsed["app"].lower())
        if key in seen:
            continue
        seen.add(key)
        items.append(parsed)
    return items


def select_batch(
    items: list[dict], index: int | None, batch_size: int
) -> list[dict]:
    """``index`` 为空返回全部，否则只返回第 ``index`` 批。"""
    if index is None:
        return list(items)
    start = index * batch_size
    return list(items[start : start + batch_size])


def _git(repo_dir: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    completed = subprocess.run(
        ["git", "-C", str(repo_dir), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if check and completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise RuntimeError(f"git {' '.join(args)} failed: {detail[:1000]}")
    return completed


def _has_open_pr(item: dict, target_repo: str, token: str) -> bool:
    if not token:
        return False
    try:
        return bool(
            find_any_pr_by_head_branch(
                target_repo,
                testgen_generate.branch_name(item["app"]),
                token,
                open_only=True,
            )
        )
    except Exception as error:  # noqa: BLE001 - 预检查失败不应阻断该应用
        log_stage(
            "testgen-batch",
            f"{item['app']}: PR 预检查失败，继续尝试创建：{error}",
        )
        return False


def plan(
    repo_dir: Path, entries: list[dict], *, target_repo: str, token: str
) -> tuple[list[dict], list[tuple[str, str]]]:
    """解析目标目录，返回 (待处理项, 跳过项)。"""
    planned: list[dict] = []
    skipped: list[tuple[str, str]] = []
    for entry in entries:
        try:
            item = testgen_scan.resolve_item(
                repo_dir=repo_dir,
                app=entry["app"],
                domain=entry["domain"],
            )
        except SystemExit as error:
            skipped.append((entry["app"], str(error)))
            continue
        if _has_open_pr(item, target_repo, token):
            skipped.append((item["app"], "已有 open PR"))
            continue
        planned.append(item)
    return planned, skipped


def add_worktree(repo_dir: Path, base_branch: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _git(
        repo_dir,
        "worktree",
        "add",
        "--detach",
        "--force",
        str(path),
        f"origin/{base_branch}",
    )


def remove_worktree(repo_dir: Path, path: Path) -> None:
    subprocess.run(
        ["git", "-C", str(repo_dir), "worktree", "remove", "--force", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )


def _run_one(
    item: dict,
    worktree: Path,
    *,
    repo_dir: Path,
    base_branch: str,
    timeout: int,
    fallback: bool,
    dry_run: bool,
) -> int:
    add_worktree(repo_dir, base_branch, worktree)
    try:
        return testgen_generate.run_generate(
            item,
            repo_dir=worktree,
            timeout=timeout,
            fallback=fallback,
            dry_run=dry_run,
        )
    finally:
        remove_worktree(repo_dir, worktree)


def run(
    *,
    repo_dir: Path,
    entries: list[dict],
    target_repo: str,
    base_branch: str,
    token: str,
    batch_size: int = DEFAULT_BATCH_SIZE,
    concurrency: int = DEFAULT_CONCURRENCY,
    timeout: int = DEFAULT_APP_TIMEOUT,
    batch_index: int | None = None,
    fallback: bool = False,
    dry_run: bool = False,
) -> int:
    if not dry_run and not token:
        raise SystemExit("GITCODE_TOKEN is required to push and open PRs")

    planned, skipped = plan(
        repo_dir, entries, target_repo=target_repo, token=token
    )
    log_stage(
        "testgen-batch",
        f"计划 {len(planned)} 个应用，跳过 {len(skipped)} 个",
    )
    for app, reason in skipped:
        log_stage("testgen-batch", f"{app}: 跳过（{reason}）")

    batches = [
        planned[index : index + batch_size]
        for index in range(0, len(planned), batch_size)
    ]
    if batch_index is not None:
        batches = batches[batch_index : batch_index + 1]

    delivered: list[str] = []
    failed: list[tuple[str, str]] = []
    workroot = Path(tempfile.mkdtemp(prefix="testgen-worktrees-"))
    try:
        for number, batch in enumerate(batches):
            if not batch:
                continue
            log_stage(
                "testgen-batch",
                f"batch {number}: {', '.join(item['app'] for item in batch)}",
            )
            with ThreadPoolExecutor(
                max_workers=max(1, min(concurrency, len(batch)))
            ) as pool:
                futures = {
                    pool.submit(
                        _run_one,
                        item,
                        workroot / f"{number}-{item['app']}",
                        repo_dir=repo_dir,
                        base_branch=base_branch,
                        timeout=timeout,
                        fallback=fallback,
                        dry_run=dry_run,
                    ): item
                    for item in batch
                }
                for future in as_completed(futures):
                    item = futures[future]
                    try:
                        code = future.result()
                    except Exception as error:  # noqa: BLE001 - 单应用失败不阻断批次
                        failed.append((item["app"], str(error)))
                        log_stage(
                            "testgen-batch", f"{item['app']}: 失败 {error}"
                        )
                        continue
                    if code == 0:
                        delivered.append(item["app"])
                    else:
                        failed.append((item["app"], f"exit {code}"))
    finally:
        shutil.rmtree(workroot, ignore_errors=True)

    log_stage(
        "testgen-batch",
        f"完成：交付 {len(delivered)}，跳过 {len(skipped)}，失败 {len(failed)}",
    )
    for app, reason in failed:
        log_stage("testgen-batch", f"FAILED {app}: {reason}")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="目标仓完整克隆目录")
    parser.add_argument("--apps", default="", help="应用列表 JSON")
    parser.add_argument("--apps-file", default="", help="从文件读取应用列表 JSON")
    parser.add_argument(
        "--target-repo",
        default=_env("TARGET_REPO", testgen_generate.DEFAULT_TARGET_REPO),
    )
    parser.add_argument(
        "--base",
        default=_env("TARGET_BRANCH", testgen_generate.DEFAULT_TARGET_BRANCH),
    )
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY)
    parser.add_argument("--timeout", type=int, default=DEFAULT_APP_TIMEOUT)
    parser.add_argument(
        "--batch-index",
        type=int,
        default=None,
        help="只跑第 N 批（从 0 开始）；留空跑全部",
    )
    parser.add_argument(
        "--fallback",
        action="store_true",
        help="AI 不可用或静态校验始终不通过时提交最小可用脚本",
    )
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    payload = (
        Path(args.apps_file).read_text(encoding="utf-8")
        if args.apps_file
        else args.apps
    )
    if not payload.strip():
        raise SystemExit("--apps 或 --apps-file 需要非空 JSON 数组")

    # deliver / run_generate 通过环境变量读取目标仓与基线分支，这里统一注入，
    # 保证命令行参数与下游行为一致。
    os.environ["TARGET_REPO"] = args.target_repo
    os.environ["TARGET_BRANCH"] = args.base

    return run(
        repo_dir=Path(args.repo),
        entries=normalize_apps(payload),
        target_repo=args.target_repo,
        base_branch=args.base,
        token=_env("GITCODE_TOKEN"),
        batch_size=args.batch_size,
        concurrency=args.concurrency,
        timeout=args.timeout,
        batch_index=args.batch_index,
        fallback=args.fallback,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    sys.exit(main())
