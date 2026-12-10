#!/usr/bin/env python3
"""conda 渠道缺产物时，回退到 docker 仓新建镜像。

``conda_ecopkgs_pr.py`` 在版本登记阶段发现上游渠道缺目标版本产物时，会把该包
写入 fallback JSON。本脚本接着完成回退：

1. 让 AI 根据软件名、conda 包名和上游地址判断它属于哪个 docker 业务域；
2. 在 ``config/upgrade-apps.yml`` 对应条目补 ``create: {app, domain}``；
   已有 docker 目标的条目跳过（升级链路已经覆盖，不需要新建）；
3. 输出可直接触发 ``create_new_images.yml`` 的 dispatch 列表；
4. ``--publish`` 时把清单改动推分支并开本仓 PR。

新建镜像复用场景一的 ``create_new_images.yml``：x86_64 生成/重放 → aarch64
重放 → 双架构原生构建与功能测试，通过后才交付 PR，保证 Dockerfile 可构建。

输入: --fallbacks / --fallbacks-json、--apps-file、--classified-out
环境: AI_API_KEY/DEEPSEEK_API_KEY、OPENCODE_BIN；--publish 需要 GITHUB_TOKEN。
组织禁用 Actions 建 PR 时只告警不失败：分支照样推上去，等人工补 PR。
输出: --classified-out 写 dispatch 列表；--publish 时更新清单并开 PR
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
sys.path.insert(0, PROJECT_ROOT)

from scripts.harness.publish_app_note import (  # noqa: E402
    PullRequestPermissionError,
    _api,
    _open_pr,
    report_missing_pr_permission,
)
from scripts.harness.upgrade_scan import load_apps  # noqa: E402
from scripts.lib import ai_provider  # noqa: E402
from scripts.lib.agent_runtime import run_agent  # noqa: E402
from scripts.lib.stage_common import log_stage  # noqa: E402
from scripts.lib.task_spec import _DOMAINS  # noqa: E402
from scripts.utils.scrape_upgrade_apps import write_yaml  # noqa: E402

_APP_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
# 新建镜像只允许普通业务域：Base / Distroless 是基础镜像专用目录，
# 不在候选范围内；AI 返回这两个或无法确定时统一落到 Others。
_EXCLUDED_DOMAINS = {"Base", "Distroless"}
_DOMAIN_MAP = {
    value.lower(): value
    for value in _DOMAINS.values()
    if value not in _EXCLUDED_DOMAINS
}
_DEFAULT_DOMAIN = "Others"
_CLASSIFY_TIMEOUT = 600
_SUPPORTED_DOMAINS = ", ".join(sorted(_DOMAIN_MAP.values()))


def _normalize(value: object) -> str:
    return re.sub(r"[-_.\s]+", "-", str(value or "").strip().lower()).strip("-")


def _canonical_domain(value: object) -> str:
    return _DOMAIN_MAP.get(str(value or "").strip().lower(), "")


def _safe_app(value: object, fallback: str) -> str:
    app = re.sub(r"[^a-z0-9._-]+", "-", str(value or "").strip().lower()).strip("-")
    if _APP_RE.fullmatch(app):
        return app
    return fallback


def load_fallbacks(path: Path | None, raw: str) -> list[dict]:
    if path is not None:
        payload = path.read_text(encoding="utf-8")
    else:
        payload = raw
    try:
        items = json.loads(payload or "[]")
    except json.JSONDecodeError as error:
        raise SystemExit(f"fallbacks 不是合法 JSON: {error}") from error
    if not isinstance(items, list):
        raise SystemExit("fallbacks 必须是 JSON 数组")
    return [item for item in items if isinstance(item, dict)]


def build_prompt(fallbacks: list[dict]) -> str:
    lines = [
        "你是 openEuler Docker 镜像仓的软件领域分类助手。",
        f"把每个软件归入且只归入以下领域之一：{_SUPPORTED_DOMAINS}。",
        "Base 和 Distroless 用于基础镜像，不参与新建镜像分类。",
        "可参考上游仓库地址；不确定时归入 Others。",
        "",
        "## 待分类软件",
        "",
    ]
    for item in fallbacks:
        lines.append(
            "- name: {name} | conda: {package} | version: {version} | "
            "source_url: {source_url}".format(
                name=str(item.get("name") or ""),
                package=str(item.get("package") or ""),
                version=str(item.get("version") or ""),
                source_url=str(item.get("source_url") or "") or "（无）",
            )
        )
    lines += [
        "",
        "## 输出契约",
        "",
        "只输出一个 JSON 对象，不要 Markdown 代码块：",
        '{"classifications":[{"name":"看板软件名","app":"docker 目录名",'
        '"domain":"领域","reason":"一句话理由"}]}',
        "app 只能包含小写字母、数字、点、横线、下划线。",
        "上游地址由 Issue 提供，不要自行查找或推测 source_url。",
    ]
    return "\n".join(lines)


def classify_fallbacks(
    fallbacks: list[dict],
    *,
    executable: Path,
    api_key: str,
    timeout: int = _CLASSIFY_TIMEOUT,
) -> dict[str, dict]:
    """返回归一化软件名 -> {app, domain, reason}。"""
    if not fallbacks:
        return {}
    # 分类只需要提示里的信息，用临时目录隔离，避免 Agent 改动工作区。
    with tempfile.TemporaryDirectory(prefix="conda-classify-") as tmp:
        result = run_agent(
            executable=Path(executable),
            role="app_classifier",
            prompt=build_prompt(fallbacks),
            workspace=Path(tmp),
            api_key=api_key,
            required_keys=("classifications",),
            timeout=timeout,
        )
    items = result.payload.get("classifications")
    if not isinstance(items, list):
        raise ValueError("classifications 必须是数组")
    decisions: dict[str, dict] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        name = _normalize(item.get("name"))
        if not name:
            continue
        decisions[name] = {
            "app": str(item.get("app") or name),
            "domain": _canonical_domain(item.get("domain")),
            "reason": str(item.get("reason") or ""),
        }
    return decisions


def plan_dispatches(
    entries: list[dict],
    fallbacks: list[dict],
    decisions: dict[str, dict],
) -> tuple[list[dict], list[dict], int]:
    """把回退项合并进清单，返回 (dispatch 列表, 跳过项, 清单改动数)。"""
    by_name: dict[str, dict] = {}
    by_package: dict[str, dict] = {}
    for entry in entries:
        name = _normalize(entry.get("name"))
        if name:
            by_name.setdefault(name, entry)
        package = (entry.get("conda") or {}).get("package")
        if package:
            by_package.setdefault(str(package), entry)

    dispatches: list[dict] = []
    skipped: list[dict] = []
    changed = 0
    seen: set[tuple[str, str, str]] = set()
    for fallback in fallbacks:
        name = str(fallback.get("name") or fallback.get("package") or "").strip()
        package = str(fallback.get("package") or "").strip()
        version = str(fallback.get("version") or "").strip()
        os_version = str(fallback.get("os_version") or "").strip().lower()
        key = (_normalize(name), version, os_version)
        if not name or not version or not os_version or key in seen:
            continue
        seen.add(key)

        entry = by_name.get(_normalize(name)) or by_package.get(package)
        if entry is not None and entry.get("docker"):
            skipped.append(
                {
                    "name": name,
                    "package": package,
                    "reason": "清单已有 docker 目标，由升级链路处理",
                }
            )
            continue

        decision = decisions.get(_normalize(name)) or {}
        default_app = _normalize(name).replace(".", "-")
        app = _safe_app(decision.get("app") or default_app, default_app)
        if not _APP_RE.fullmatch(app):
            skipped.append(
                {
                    "name": name,
                    "package": package,
                    "reason": f"无法确定合法的 docker app 名（{app!r}）",
                }
            )
            continue
        domain = _canonical_domain(decision.get("domain")) or _DEFAULT_DOMAIN
        source_url = str(
            (entry or {}).get("source_url") or fallback.get("source_url") or ""
        ).strip()
        if not source_url.startswith("https://"):
            skipped.append(
                {
                    "name": name,
                    "package": package,
                    "reason": "缺少上游 HTTPS 地址，无法新建镜像",
                }
            )
            continue

        if entry is None:
            entry = {"name": name}
            if package:
                entry["conda"] = {"package": package}
            entries.append(entry)
            by_name[_normalize(name)] = entry
            if package:
                by_package[package] = entry
            changed += 1
        before = json.dumps(entry, ensure_ascii=False, sort_keys=True)
        entry["create"] = {"app": app, "domain": domain}
        entry.setdefault("version", version)
        entry.setdefault("source_url", source_url)
        if json.dumps(entry, ensure_ascii=False, sort_keys=True) != before:
            changed += 1

        dispatches.append(
            {
                "name": name,
                "app": app,
                "domain": domain,
                "version": version,
                "os_version": os_version,
                "source_url": source_url,
                "reason": str(decision.get("reason") or fallback.get("reason") or ""),
            }
        )
    return dispatches, skipped, changed


def dispatch_images(
    dispatches: list[dict], *, repo: str, ref: str, token: str
) -> None:
    """触发场景一新建镜像（内部已是 x86/arm 双架构重放 + 原生验证）。"""
    url = (
        f"https://api.github.com/repos/{repo}/actions/workflows/"
        "create_new_images.yml/dispatches"
    )
    for item in dispatches:
        inputs = {
            "operation": "scenario_one",
            "app": item["app"],
            "version": item["version"],
            "os_version": item["os_version"],
            "domain": item["domain"],
            "source_url": item["source_url"],
        }
        log_stage(
            "conda-fallback",
            f"触发新建镜像 {item['app']} {item['version']} "
            f"({item['os_version']}/{item['domain']})",
        )
        status, payload = _api(
            "POST", url, token, {"ref": ref, "inputs": inputs}
        )
        if status not in (200, 201, 204):
            message = payload.get("message") if isinstance(payload, dict) else payload
            raise SystemExit(f"trigger create_new_images failed ({status}): {message}")


def _git(workspace: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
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


def publish_manifest(
    *,
    workspace: Path,
    apps_file: Path,
    repo: str,
    token: str,
    base: str,
    branch: str,
    run_url: str,
) -> str:
    """提交清单改动并开 PR；没有改动时返回空串。"""
    relative = apps_file.resolve().relative_to(workspace.resolve()).as_posix()
    base_ref = f"refs/remotes/origin/{base}"
    _git(
        workspace,
        "fetch",
        "--no-tags",
        "--depth=1",
        "origin",
        f"+refs/heads/{base}:{base_ref}",
    )
    _git(workspace, "checkout", "-B", branch, base_ref)
    _git(workspace, "add", relative)
    if _git(workspace, "diff", "--cached", "--quiet", check=False).returncode == 0:
        return ""

    commit_name = os.environ.get("GIT_COMMIT_NAME", "github-actions[bot]")
    commit_email = os.environ.get(
        "GIT_COMMIT_EMAIL", "github-actions[bot]@users.noreply.github.com"
    )
    _git(
        workspace,
        "-c",
        f"user.name={commit_name}",
        "-c",
        f"user.email={commit_email}",
        "commit",
        "-m",
        "chore(upgrade-apps): register conda fallback image targets",
    )
    _git(workspace, "push", "origin", f"+refs/heads/{branch}:refs/heads/{branch}")

    body = [
        "## conda 回退：新建 docker 镜像",
        "",
        "- 触发原因：conda 上游渠道缺少目标版本的 x86_64/aarch64 产物，版本无法登记；",
        f"- 本 PR 在 `{relative}` 对应条目补 `create: {{app, domain}}`，"
        "后续扫描会按场景一新建镜像；",
        "- 本轮已触发 `create_new_images.yml`：镜像要先在 x86_64 与 arm64 容器里"
        "重放、再通过双架构原生构建与功能测试才会交付 PR。该运行独立于本 PR，"
        "故本 PR 以 **draft** 提交——**等对应运行交付成功后再转正式并合并**，"
        "否则清单会先于镜像入库。",
    ]
    if run_url:
        body.append(f"- 来源运行：{run_url}")
    try:
        return _open_pr(
            repo=repo,
            token=token,
            branch=branch,
            base=base,
            title="chore(upgrade-apps): add conda fallback image targets",
            body="\n".join(body) + "\n",
            # 清单要在对应镜像入库后才生效，因此先开 draft，等场景一交付后再转正式。
            draft=True,
        )
    except PullRequestPermissionError as error:
        # 镜像已 dispatch、分支已推送；建不了 PR 只降级告警，不判失败。
        report_missing_pr_permission(
            str(error), target=branch, repo=repo, base=base
        )
        return ""


def run(
    *,
    fallbacks: list[dict],
    apps_file: Path,
    classified_out: Path,
    workspace: Path,
    executable: str = "",
    api_key: str = "",
    publish: bool = False,
    dispatch: bool = False,
    repo: str = "",
    token: str = "",
    base: str = "main",
    branch: str = "",
    run_url: str = "",
) -> dict:
    entries = load_apps(apps_file)
    decisions: dict[str, dict] = {}
    if fallbacks:
        if executable and api_key:
            try:
                decisions = classify_fallbacks(
                    fallbacks, executable=Path(executable), api_key=api_key
                )
            except Exception as error:  # noqa: BLE001 - 分类失败不能阻断新建
                log_stage(
                    "conda-fallback",
                    f"AI 领域分类失败，回退 {_DEFAULT_DOMAIN}: {error}",
                )
        else:
            log_stage(
                "conda-fallback",
                f"缺少 AI 凭证/opencode，领域回退 {_DEFAULT_DOMAIN}",
            )

    dispatches, skipped, changed = plan_dispatches(entries, fallbacks, decisions)
    if changed:
        write_yaml(entries, apps_file)

    classified_out.parent.mkdir(parents=True, exist_ok=True)
    classified_out.write_text(
        json.dumps(dispatches, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # 先触发镜像新建，再尝试补清单 PR：PR 失败不应吞掉本轮新建。
    if dispatch and dispatches and repo and token:
        dispatch_images(dispatches, repo=repo, ref=base, token=token)

    pr_url = ""
    if publish and changed and token and repo:
        branch = branch.strip() or (
            f"auto/conda-fallback/{os.environ.get('GITHUB_RUN_ID', 'local')}-"
            f"{os.environ.get('GITHUB_RUN_ATTEMPT', '1')}"
        )
        pr_url = publish_manifest(
            workspace=workspace,
            apps_file=apps_file,
            repo=repo,
            token=token,
            base=base,
            branch=branch,
            run_url=run_url,
        )

    summary = {
        "dispatches": dispatches,
        "skipped": skipped,
        "manifest_changed": changed,
        "pr_url": pr_url,
    }
    log_stage(
        "conda-fallback",
        f"回退新建 {len(dispatches)} 个，跳过 {len(skipped)} 个，"
        f"清单改动 {changed} 处",
    )
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fallbacks", type=Path)
    parser.add_argument("--fallbacks-json", default="")
    parser.add_argument(
        "--apps-file",
        type=Path,
        default=Path(PROJECT_ROOT) / "config" / "upgrade-apps.yml",
    )
    parser.add_argument("--classified-out", required=True, type=Path)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument(
        "--dispatch",
        action="store_true",
        help="按分类结果直接触发 create_new_images.yml",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path(os.environ.get("GITHUB_WORKSPACE", PROJECT_ROOT)),
    )
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    parser.add_argument("--base", default=os.environ.get("GITHUB_REF_NAME", "main"))
    parser.add_argument("--branch", default="")
    parser.add_argument("--token", default=os.environ.get("GITHUB_TOKEN", ""))
    parser.add_argument("--run-url", default="")
    args = parser.parse_args()

    fallbacks = load_fallbacks(args.fallbacks, args.fallbacks_json)
    executable = os.environ.get("OPENCODE_BIN") or shutil.which("opencode") or ""
    summary = run(
        fallbacks=fallbacks,
        apps_file=args.apps_file.resolve(),
        classified_out=args.classified_out.resolve(),
        workspace=args.workspace.resolve(),
        executable=executable,
        api_key=ai_provider.api_key(),
        publish=args.publish,
        dispatch=args.dispatch,
        repo=args.repo,
        token=args.token,
        base=args.base,
        branch=args.branch,
        run_url=args.run_url,
    )
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
