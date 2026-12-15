#!/usr/bin/env python3
"""关闭「应用不存在」的【自动升级需求】Issue。

场景二只处理已在目标仓存在的应用；应用不在清单、docker 仓与 conda 仓时，
``upgrade_scan`` 会在发现阶段直接退出，Issue 永远无法收敛。本脚本把这些
请求挑出来，回帖说明原因并关闭，避免反复占用流水线。

判定条件（全部满足才关闭）：

1. 标题匹配 ``【自动升级需求】upgrade <app> to <version> on openEuler <os>``；
2. Issue 仍为 open；
3. Issue 已带有流水线失败回帖（证明确实尝试过）；
4. ``<app>`` 不在 ``config/upgrade-apps.yml``、目标 docker 仓与 conda 仓中。

用法::

    python scripts/utils/close_missing_app_issues.py \
        --target-repo openeuler/openeuler-docker-images --dry-run

环境: GITCODE_TOKEN（bot：发评论）；
      GITCODE_ISSUE_TOKEN（读 Issue 与关单；留空回退 GITCODE_TOKEN）
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

import requests
import yaml

PROJECT_ROOT = str(Path(__file__).resolve().parent.parent.parent)
sys.path.insert(0, PROJECT_ROOT)

from scripts.harness.testgen_scan import normalize_name  # noqa: E402

API = "https://gitcode.com/api/v5"
CONDA_REPO = "openeuler/conda-ecopkgs"
DEFAULT_DOMAINS = ("AI", "Bigdata", "Cloud", "Database", "HPC", "Others", "Storage")
DEFAULT_APPS_FILE = os.path.join(PROJECT_ROOT, "config", "upgrade-apps.yml")

_UPGRADE_RE = re.compile(
    r"^\s*【自动升级需求】\s*upgrade\s+(?P<app>.+?)\s+to\s+\S+\s+on\s+openEuler",
    re.IGNORECASE,
)
_PIPELINE_FAILURE_MARKER = "自动升级流水线未完成"
_OUR_MARKER = "本 Issue 由维护脚本自动关闭"

_COMMENT_TEMPLATE = """\
## 已关闭：应用尚未入库，升级流水线无法处理

- **应用**：{app}
- **原因**：该应用不在 `config/upgrade-apps.yml` 清单、不在目标 docker 仓，
  也不在 `openeuler/conda-ecopkgs` 中，升级流水线在发现阶段无法定位目标目录。
- **后续**：如需新增该镜像，请按新建镜像格式重新提交：
  `【自动升级需求】add <app> <version> docker image on openEuler <os>`。

> 本 Issue 由维护脚本自动关闭。
"""


def parse_upgrade_app(title: str) -> str | None:
    """从升级 Issue 标题里取出应用名；不匹配返回 None。"""
    match = _UPGRADE_RE.match(title or "")
    if not match:
        return None
    app = match.group("app").strip()
    return app or None


def manifest_names(path: str | Path = DEFAULT_APPS_FILE) -> set[str]:
    """清单里出现过的全部名字（name / aliases / docker.app / conda.package / create.app）。"""
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    entries = data.get("apps") if isinstance(data, dict) else data
    names: set[str] = set()
    for entry in entries or []:
        if not isinstance(entry, dict):
            continue
        values = [entry.get("name")]
        aliases = entry.get("aliases")
        if isinstance(aliases, str):
            values.append(aliases)
        elif isinstance(aliases, list):
            values.extend(aliases)
        for key, field in (
            ("docker", "app"),
            ("conda", "package"),
            ("create", "app"),
        ):
            target = entry.get(key)
            if isinstance(target, dict):
                values.append(target.get(field))
        for value in values:
            if value:
                names.add(normalize_name(str(value)))
    return names


def _get(session: requests.Session, path: str, **kwargs):
    """统一 GET：429/5xx 退避重试，404 返回 None。"""
    for attempt in range(6):
        response = session.get(f"{API}/{path}", timeout=40, **kwargs)
        if response.status_code == 404:
            return None
        if response.status_code in (429, 500, 502, 503, 504) and attempt < 5:
            retry_after = response.headers.get("Retry-After", "").strip()
            delay = int(retry_after) if retry_after.isdigit() else 15 * (attempt + 1)
            time.sleep(min(delay, 90))
            continue
        response.raise_for_status()
        return response.json()
    return None


def list_open_issues(session: requests.Session, repo: str) -> list[dict]:
    issues: list[dict] = []
    page = 1
    while True:
        data = _get(
            session,
            f"repos/{repo}/issues",
            params={"state": "open", "per_page": 100, "page": page},
        )
        if not isinstance(data, list) or not data:
            break
        issues.extend(data)
        if len(data) < 100:
            break
        page += 1
    return issues


def repo_dirs(
    session: requests.Session, repo: str, path: str, max_pages: int = 6
) -> set[str]:
    """列出目录下一级子目录名（normalized）；分页不可靠时按去重停止。"""
    names: set[str] = set()
    for page in range(1, max_pages + 1):
        data = _get(
            session,
            f"repos/{repo}/contents/{path}",
            params={"per_page": 100, "page": page},
        )
        if not isinstance(data, list) or not data:
            break
        before = len(names)
        for item in data:
            if item.get("type") == "dir":
                names.add(normalize_name(str(item.get("name"))))
        if len(names) == before or len(data) < 100:
            break
    return names


def issue_comments(session: requests.Session, repo: str, number: int) -> list[str]:
    data = _get(
        session,
        f"repos/{repo}/issues/{number}/comments",
        params={"per_page": 100},
    )
    if not isinstance(data, list):
        return []
    return [str(item.get("body") or "") for item in data]


def is_missing(app: str, *, manifest: set[str], docker: set[str], conda: set[str]) -> bool:
    key = normalize_name(app)
    return key not in manifest and key not in docker and key not in conda


def _patch_closed(session: requests.Session, repo: str, issue: dict) -> bool:
    owner, name = repo.split("/", 1)
    payload = {
        "repo": name,
        "title": issue.get("title"),
        "body": issue.get("body") or "",
        "state": "closed",
    }
    # GitCode 把「已完成」与 closed 绑定；个别仓库允许「已拒绝」，依次回退。
    for status in ("已完成", "已拒绝", ""):
        body = dict(payload)
        if status:
            body["status"] = status
        for attempt in range(3):
            response = session.patch(
                f"{API}/repos/{owner}/{name}/issues/{issue['number']}",
                json=body,
                timeout=40,
            )
            if response.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(5 * (attempt + 1))
                continue
            if response.ok:
                return True
            break
    return False


def run(
    *,
    issue_session: requests.Session,
    comment_session: requests.Session,
    repo: str,
    dry_run: bool,
    limit: int = 0,
) -> int:
    """读 Issue / 关单用 issue_session，发评论用 comment_session。"""
    manifest = manifest_names()
    docker: set[str] = set()
    for domain in DEFAULT_DOMAINS:
        docker |= repo_dirs(issue_session, repo, domain)
    conda = repo_dirs(issue_session, CONDA_REPO, "packages")

    issues = list_open_issues(issue_session, repo)
    comments_cache: dict[int, list[str]] = {}

    def comments_of(number: int) -> list[str]:
        if number not in comments_cache:
            comments_cache[number] = issue_comments(issue_session, repo, number)
            # GitCode 的 Issue 接口限流很紧，逐个请求之间留出间隔。
            time.sleep(0.8)
        return comments_cache[number]

    candidates: list[tuple[dict, str]] = []
    for issue in issues:
        app = parse_upgrade_app(str(issue.get("title") or ""))
        if app is None:
            continue
        if not is_missing(app, manifest=manifest, docker=docker, conda=conda):
            continue
        if not any(
            _PIPELINE_FAILURE_MARKER in body
            for body in comments_of(int(issue["number"]))
        ):
            continue
        candidates.append((issue, app))

    if limit > 0:
        candidates = candidates[:limit]
    print(f"candidates={len(candidates)}")
    for issue, app in candidates:
        print(f"#{issue['number']}\t{app}")

    closed = 0
    failed = 0
    for issue, app in candidates:
        number = int(issue["number"])
        if dry_run:
            continue
        if not any(_OUR_MARKER in body for body in comments_of(number)):
            response = comment_session.post(
                f"{API}/repos/{repo}/issues/{number}/comments",
                json={"body": _COMMENT_TEMPLATE.format(app=app)},
                timeout=40,
            )
            if not response.ok:
                failed += 1
                print(f"#{number} comment failed: {response.status_code}")
                continue
        if _patch_closed(issue_session, repo, issue):
            closed += 1
            print(f"#{number} closed")
        else:
            failed += 1
            print(f"#{number} close failed")

    print(f"done: candidates={len(candidates)} closed={closed} failed={failed} dry_run={dry_run}")
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-repo", default="openeuler/openeuler-docker-images")
    parser.add_argument("--token", default=os.environ.get("GITCODE_TOKEN", ""))
    parser.add_argument(
        "--issue-token",
        default=os.environ.get("GITCODE_ISSUE_TOKEN", ""),
        help="Issue 读取 / 关单用的 token；留空回退 --token",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--limit", type=int, default=0, help="最多处理几个（0=不限）")
    args = parser.parse_args(argv)

    if not args.token:
        raise SystemExit("GITCODE_TOKEN is required")

    def _new_session(token: str) -> requests.Session:
        session = requests.Session()
        session.trust_env = False
        session.headers.update({"Authorization": f"Bearer {token}"})
        return session

    comment_session = _new_session(args.token)
    issue_token = (args.issue_token or "").strip() or args.token
    issue_session = (
        comment_session if issue_token == args.token else _new_session(issue_token)
    )
    return run(
        issue_session=issue_session,
        comment_session=comment_session,
        repo=args.target_repo,
        dry_run=args.dry_run,
        limit=args.limit,
    )


if __name__ == "__main__":
    sys.exit(main())
