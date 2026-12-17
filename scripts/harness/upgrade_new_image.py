#!/usr/bin/env python3
"""场景二发现清单外软件：调用场景一新建镜像，成功后写入软件清单。

流程：
1. ``resolve``：清单外软件没有领域信息，先按 AI 分类（缺凭证/失败回退 Others），
   供派发场景一和后续写清单使用；
2. 由工作流 ``gh workflow run create_new_images.yml`` 派发场景一；
3. ``wait``：轮询 GitHub Actions，等待本次派发的场景一工作流完成；只有结论为
   success 才算「新建成功」；
4. ``register``：等待成功后把软件写入 ``config/upgrade-apps.yml``（docker 目标，
   找到同名 conda 包时一并写 conda 目标），并复用回退链路的直推逻辑落到 base。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
sys.path.insert(0, PROJECT_ROOT)

from scripts.harness import conda_image_fallback  # noqa: E402
from scripts.harness.publish_app_note import _api  # noqa: E402
from scripts.harness.upgrade_scan import load_apps  # noqa: E402
from scripts.lib.stage_common import log_stage  # noqa: E402
from scripts.utils.scrape_upgrade_apps import write_yaml  # noqa: E402

DEFAULT_WORKFLOW = "create_new_images.yml"
DEFAULT_POLL_SECONDS = 30
DEFAULT_TIMEOUT_SECONDS = 23 * 60 * 60
_CLOCK_SKEW_SECONDS = 120
_REGISTER_COMMIT_SUBJECT = (
    "chore(upgrade-apps): register image created by scenario one"
)


def _normalize(value: object) -> str:
    return re.sub(r"[-_.\s]+", "-", str(value or "").strip().lower()).strip("-")


def _parse_time(value: object) -> float:
    text = str(value or "").strip()
    if not text:
        return 0.0
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return 0.0
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def expected_display_title(item: Mapping[str, Any]) -> str:
    """场景一派发后 GitHub Actions 生成的 run 标题（create_new_images.yml）。"""
    return (
        f"scenario_one / {item.get('app', '')} {item.get('version', '')} "
        f"/ {item.get('os_version', '')}"
    )


def resolve_domain(
    item: Mapping[str, Any],
    *,
    executable: str = "",
    api_key: str = "",
    timeout: int = 600,
) -> str:
    """确定新建镜像的领域；清单外软件没有预置值时让 AI 分类并回退 Others。"""
    if not item.get("classify_domain"):
        domain = conda_image_canonical(item.get("domain"))
        return domain or "Others"
    fallback = "Others"
    if executable and api_key:
        payload = [
            {
                "name": str(item.get("name") or item.get("app") or ""),
                "package": str(item.get("conda_package") or ""),
                "version": str(item.get("version") or ""),
                "source_url": str(item.get("source_url") or ""),
            }
        ]
        try:
            decisions = conda_image_fallback.classify_fallbacks(
                payload,
                executable=Path(executable),
                api_key=api_key,
                timeout=timeout,
            )
        except Exception as error:  # noqa: BLE001 - 分类失败不能阻断新建
            log_stage(
                "upgrade-new-image",
                f"AI 领域分类失败，回退 {fallback}: {error}",
            )
        else:
            key = _normalize(payload[0]["name"])
            decision = decisions.get(key) or {}
            domain = conda_image_canonical(decision.get("domain"))
            if domain:
                return domain
    else:
        log_stage(
            "upgrade-new-image",
            f"缺少 AI 凭证/opencode，领域回退 {fallback}",
        )
    return fallback


def conda_image_canonical(value: object) -> str:
    """规范化到合法业务领域；Base/Distroless 等无效值返回空串。"""
    return conda_image_fallback._canonical_domain(value)


def find_dispatched_run(
    runs: list[object],
    *,
    item: Mapping[str, Any],
    dispatched_after: str = "",
) -> Mapping[str, Any] | None:
    """从工作流运行列表里找出本次派发的场景一运行。"""
    title = " ".join(expected_display_title(item).split())
    threshold = _parse_time(dispatched_after)
    if threshold:
        threshold -= _CLOCK_SKEW_SECONDS
    matches: list[tuple[float, int, Mapping[str, Any]]] = []
    for raw in runs:
        if not isinstance(raw, Mapping):
            continue
        raw_title = " ".join(
            str(raw.get("display_title") or raw.get("displayTitle") or "").split()
        )
        if raw_title != title:
            continue
        created_raw = raw.get("created_at") or raw.get("createdAt") or ""
        created = _parse_time(created_raw)
        if threshold and created and created < threshold:
            continue
        try:
            run_id = int(raw.get("id") or raw.get("databaseId") or 0)
        except (TypeError, ValueError):
            continue
        if run_id <= 0:
            continue
        matches.append((created, run_id, raw))
    if not matches:
        return None
    matches.sort(key=lambda entry: (entry[0], entry[1]))
    return matches[0][2]


def _list_workflow_runs(
    *,
    repo: str,
    workflow: str,
    token: str,
    api_fn: Callable[..., tuple[int, object]],
) -> list[object]:
    url = (
        f"https://api.github.com/repos/{repo}/actions/workflows/"
        f"{workflow}/runs?event=workflow_dispatch&per_page=50"
    )
    status, payload = api_fn("GET", url, token)
    if status != 200 or not isinstance(payload, Mapping):
        detail = payload.get("message") if isinstance(payload, Mapping) else payload
        raise SystemExit(
            f"list workflow runs failed ({status}): {detail}"
        )
    runs = payload.get("workflow_runs")
    if not isinstance(runs, list):
        raise SystemExit("list workflow runs returned no workflow_runs array")
    return runs


def wait_for_workflow_run(
    *,
    repo: str,
    workflow: str,
    item: Mapping[str, Any],
    token: str,
    dispatched_after: str = "",
    run_url_out: Path | None = None,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
    poll_seconds: float = DEFAULT_POLL_SECONDS,
    api_fn: Callable[..., tuple[int, object]] = _api,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> dict[str, object]:
    """等待本次派发的场景一工作流完成；只有 success 才返回。"""
    if not token:
        raise SystemExit("GITHUB_TOKEN is required to wait for scenario one")
    if not repo:
        raise SystemExit("repo is required to wait for scenario one")
    deadline = clock() + max(1, int(timeout_seconds))
    run: Mapping[str, Any] | None = None
    while run is None:
        runs = _list_workflow_runs(
            repo=repo, workflow=workflow, token=token, api_fn=api_fn
        )
        run = find_dispatched_run(
            runs, item=item, dispatched_after=dispatched_after
        )
        if run is not None:
            break
        if clock() >= deadline:
            raise SystemExit(
                f"等待场景一工作流 {workflow} 启动超时"
                f"（app={item.get('app')} version={item.get('version')}）"
            )
        log_stage(
            "upgrade-new-image",
            f"等待场景一工作流启动: {expected_display_title(item)}",
        )
        sleep(poll_seconds)
    try:
        run_id = int(run.get("id") or run.get("databaseId") or 0)
    except (TypeError, ValueError):
        run_id = 0
    if run_id <= 0:
        raise SystemExit("场景一工作流运行 ID 无效")
    fallback_url = str(run.get("html_url") or run.get("url") or "")
    while True:
        status, payload = api_fn(
            "GET",
            f"https://api.github.com/repos/{repo}/actions/runs/{run_id}",
            token,
        )
        if status != 200 or not isinstance(payload, Mapping):
            detail = (
                payload.get("message") if isinstance(payload, Mapping) else payload
            )
            raise SystemExit(
                f"读取场景一工作流运行失败 ({status}): {detail}"
            )
        run_status = str(payload.get("status") or "")
        conclusion = str(payload.get("conclusion") or "")
        run_url = str(payload.get("html_url") or fallback_url)
        if run_status == "completed":
            if conclusion == "success":
                if run_url_out is not None:
                    run_url_out.parent.mkdir(parents=True, exist_ok=True)
                    run_url_out.write_text(run_url, encoding="utf-8")
                log_stage(
                    "upgrade-new-image",
                    f"场景一新建成功: {item.get('app')} "
                    f"{item.get('version')} ({run_url})",
                )
                return {
                    "run_id": run_id,
                    "url": run_url,
                    "conclusion": conclusion,
                }
            raise SystemExit(
                f"场景一新建镜像失败: run {run_id} "
                f"conclusion={conclusion or 'unknown'} {run_url}"
            )
        if clock() >= deadline:
            raise SystemExit(
                f"等待场景一工作流完成超时: run {run_id} {run_url}"
            )
        log_stage(
            "upgrade-new-image",
            f"等待场景一工作流完成: run {run_id} status={run_status}",
        )
        sleep(poll_seconds)


def register_entry(
    entries: list[dict],
    item: Mapping[str, Any],
    *,
    domain: str = "",
    source_url: str = "",
) -> bool:
    """把新建成功的软件写入内存中的清单条目；有改动返回 True。"""
    name = str(item.get("name") or item.get("app") or "").strip()
    app = str(item.get("app") or "").strip()
    package = str(item.get("conda_package") or "").strip()
    resolved_domain = conda_image_canonical(domain)
    if not resolved_domain:
        resolved_domain = conda_image_canonical(item.get("domain")) or "Others"
    keys = {
        _normalize(value)
        for value in (name, app, package)
        if str(value or "").strip()
    }
    entry: dict | None = None
    for candidate in entries:
        candidate_keys = {
            _normalize(candidate.get("name")),
            _normalize((candidate.get("docker") or {}).get("app")),
            _normalize((candidate.get("conda") or {}).get("package")),
        }
        if keys & candidate_keys:
            entry = candidate
            break
    changed = False
    if entry is None:
        entry = {"name": name or app}
        entries.append(entry)
        changed = True
    before = json.dumps(entry, ensure_ascii=False, sort_keys=True)
    if app:
        docker = entry.get("docker")
        if not isinstance(docker, dict) or not docker.get("app"):
            entry["docker"] = {"app": app, "domain": resolved_domain}
        create = entry.get("create")
        if isinstance(create, dict) and create.get("app") == app:
            entry.pop("create", None)
    if package and not entry.get("conda"):
        entry["conda"] = {"package": package}
    source = str(source_url or item.get("source_url") or "").strip()
    if source and not entry.get("source_url"):
        entry["source_url"] = source
    if json.dumps(entry, ensure_ascii=False, sort_keys=True) != before:
        changed = True
    return changed


def _git(
    workspace: Path, *args: str, check: bool = True
) -> subprocess.CompletedProcess:
    completed = subprocess.run(
        ["git", "-C", str(workspace), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if check and completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()
        raise SystemExit(f"git {' '.join(args[:2])} failed: {detail[:1000]}")
    return completed


def publish_registration_manifest(
    *,
    item: Mapping[str, Any],
    domain: str,
    workspace: Path,
    apps_file: Path,
    repo: str,
    base: str,
    branch: str,
    run_url: str = "",
    attempts: int = 5,
) -> tuple[bool, list[str]]:
    """在最新 base 上语义合并清单后快进推送，避免并发追加导致 patch 冲突。"""
    relative = apps_file.resolve().relative_to(workspace.resolve()).as_posix()
    base_ref = f"refs/remotes/origin/{base}"
    commit_name = os.environ.get("GIT_COMMIT_NAME", "github-actions[bot]")
    commit_email = os.environ.get(
        "GIT_COMMIT_EMAIL", "github-actions[bot]@users.noreply.github.com"
    )
    body = (
        "场景二升级时发现不在软件清单里的软件，已通过场景一新建镜像；"
        f"清单直接落到 {base}，不再等 PR。"
    )
    if run_url:
        body += f"\n\n来源运行：{run_url}"

    head = ""
    for _ in range(max(1, attempts)):
        _git(
            workspace,
            "fetch",
            "--no-tags",
            "--depth=1",
            "origin",
            f"+refs/heads/{base}:{base_ref}",
        )
        _git(workspace, "checkout", "-f", "-B", branch, base_ref)
        entries = load_apps(apps_file)
        changed = register_entry(
            entries,
            item,
            domain=domain,
            source_url=str(item.get("source_url") or ""),
        )
        if not changed:
            return False, []
        write_yaml(entries, apps_file)
        _git(workspace, "add", relative)
        if not _git(
            workspace, "diff", "--cached", "--name-only", check=False
        ).stdout.strip():
            return False, []
        _git(
            workspace,
            "-c",
            f"user.name={commit_name}",
            "-c",
            f"user.email={commit_email}",
            "commit",
            "-m",
            _REGISTER_COMMIT_SUBJECT,
            "-m",
            body,
        )
        head = _git(workspace, "rev-parse", "HEAD").stdout.strip()
        if _git(
            workspace,
            "push",
            "origin",
            f"HEAD:refs/heads/{base}",
            check=False,
        ).returncode == 0:
            break
    if not head:
        raise SystemExit(f"清单改动未能推送到 {repo}@{base}：没有生成提交")
    remote = _git(workspace, "ls-remote", "origin", f"refs/heads/{base}")
    if head not in remote.stdout:
        raise SystemExit(
            f"清单改动未能推送到 {repo}@{base}（本地 {head[:12]}），"
            "本轮不视为已登记"
        )
    return True, [relative]


def register_in_manifest(
    item: Mapping[str, Any],
    *,
    domain: str,
    apps_file: Path,
    workspace: Path,
    repo: str,
    base: str,
    branch: str,
    run_url: str = "",
    publish: bool = True,
    publish_fn: Callable[..., list[str]] | None = None,
) -> dict[str, object]:
    """把软件写入清单并推到 base（默认按最新 base 语义合并后快进推送）。"""
    if publish and publish_fn is None:
        changed, pushed = publish_registration_manifest(
            item=item,
            domain=domain,
            workspace=workspace,
            apps_file=apps_file,
            repo=repo,
            base=base,
            branch=branch,
            run_url=run_url,
        )
        log_stage(
            "upgrade-new-image",
            f"已处理清单 {item.get('name') or item.get('app')} "
            f"(docker={item.get('app')} domain={domain})，"
            f"改动={'是' if changed else '否'}，已推 {len(pushed)} 个文件",
        )
        return {"manifest_changed": changed, "manifest_pushed": pushed}
    entries = load_apps(apps_file)
    changed = register_entry(
        entries,
        item,
        domain=domain,
        source_url=str(item.get("source_url") or ""),
    )
    if not changed:
        log_stage(
            "upgrade-new-image",
            f"清单已包含 {item.get('name') or item.get('app')}，无需写入",
        )
        return {"manifest_changed": False, "manifest_pushed": []}
    write_yaml(entries, apps_file)
    pushed: list[str] = []
    if publish:
        body = (
            "场景二升级时发现不在软件清单里的软件，已通过场景一新建镜像；"
            f"清单直接落到 {base}，不再等 PR。"
        )
        if run_url:
            body += f"\n\n来源运行：{run_url}"
        pushed = publish_fn(
            workspace=workspace,
            apps_file=apps_file,
            repo=repo,
            base=base,
            branch=branch,
            run_url=run_url,
            commit_subject=_REGISTER_COMMIT_SUBJECT,
            commit_body=body,
        )
    log_stage(
        "upgrade-new-image",
        f"已写入清单 {item.get('name') or item.get('app')} "
        f"(docker={item.get('app')} domain={domain})，已推 {len(pushed)} 个文件",
    )
    return {"manifest_changed": True, "manifest_pushed": pushed}


def _load_item(raw: str) -> dict:
    try:
        item = json.loads(raw or "{}")
    except json.JSONDecodeError as error:
        raise SystemExit(f"--item is not valid JSON: {error}") from error
    if not isinstance(item, dict):
        raise SystemExit("--item must be a JSON object")
    return item


def _write_github_output(values: Mapping[str, object]) -> None:
    path = os.environ.get("GITHUB_OUTPUT", "")
    if not path:
        raise SystemExit("GITHUB_OUTPUT is not set (not running in Actions)")
    with open(path, "a", encoding="utf-8") as handle:
        for key, value in values.items():
            handle.write(f"{key}={value}\n")


def _resolve_command(args: argparse.Namespace) -> int:
    from scripts.lib import ai_provider

    item = _load_item(args.item)
    executable = args.executable or os.environ.get("OPENCODE_BIN", "")
    if not executable:
        executable = shutil.which("opencode") or ""
    domain = resolve_domain(
        item,
        executable=executable,
        api_key=args.api_key or ai_provider.api_key(),
        timeout=args.timeout,
    )
    if args.github_output:
        _write_github_output({"domain": domain})
    else:
        print(json.dumps({"domain": domain}, ensure_ascii=False))
    return 0


def _wait_command(args: argparse.Namespace) -> int:
    item = _load_item(args.item)
    token = args.token or os.environ.get("GITHUB_TOKEN", "")
    result = wait_for_workflow_run(
        repo=args.repo,
        workflow=args.workflow,
        item=item,
        token=token,
        dispatched_after=args.dispatched_after,
        run_url_out=args.run_url_out,
        timeout_seconds=args.timeout_seconds,
        poll_seconds=args.poll_seconds,
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0


def _register_command(args: argparse.Namespace) -> int:
    item = _load_item(args.item)
    result = register_in_manifest(
        item,
        domain=args.domain or str(item.get("domain") or ""),
        apps_file=args.apps_file.resolve(),
        workspace=args.workspace.resolve(),
        repo=args.repo,
        base=args.base,
        branch=args.branch,
        run_url=args.run_url,
        publish=not args.no_publish,
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    resolve = commands.add_parser(
        "resolve", help="分类清单外软件的领域，输出给场景一派发"
    )
    resolve.add_argument("--item", required=True)
    resolve.add_argument("--executable", default="")
    resolve.add_argument("--api-key", default="")
    resolve.add_argument("--timeout", type=int, default=600)
    resolve.add_argument("--github-output", action="store_true")
    resolve.set_defaults(handler=_resolve_command)

    wait = commands.add_parser(
        "wait", help="等待本次派发的场景一工作流成功"
    )
    wait.add_argument("--item", required=True)
    wait.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    wait.add_argument("--workflow", default=DEFAULT_WORKFLOW)
    wait.add_argument("--dispatched-after", default="")
    wait.add_argument("--token", default="")
    wait.add_argument("--run-url-out", type=Path)
    wait.add_argument(
        "--timeout-seconds", type=int, default=DEFAULT_TIMEOUT_SECONDS
    )
    wait.add_argument(
        "--poll-seconds", type=float, default=DEFAULT_POLL_SECONDS
    )
    wait.set_defaults(handler=_wait_command)

    register = commands.add_parser(
        "register", help="把场景一新建成功的软件写入软件清单"
    )
    register.add_argument("--item", required=True)
    register.add_argument("--domain", default="")
    register.add_argument(
        "--apps-file",
        type=Path,
        default=Path(PROJECT_ROOT) / "config" / "upgrade-apps.yml",
    )
    register.add_argument(
        "--workspace",
        type=Path,
        default=Path(os.environ.get("GITHUB_WORKSPACE", PROJECT_ROOT)),
    )
    register.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    register.add_argument(
        "--base", default=os.environ.get("GITHUB_REF_NAME", "main")
    )
    register.add_argument("--branch", default="")
    register.add_argument("--run-url", default="")
    register.add_argument("--no-publish", action="store_true")
    register.set_defaults(handler=_register_command)

    args = parser.parse_args()
    return int(args.handler(args))


if __name__ == "__main__":
    sys.exit(main())
