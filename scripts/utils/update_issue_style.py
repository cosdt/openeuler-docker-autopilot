#!/usr/bin/env python3
"""One-off migration: normalize bot-created auto-upgrade Issue style.

Target style follows Issue #1911: title
``【自动升级需求】upgrade <app> on openEuler`` and body table contains
软件名 / 源码仓库 / 软件版本 / openEuler 版本 plus any non-empty evidence rows.
Empty ``（空）`` rows are removed. Only open scenario-two Issues created by
``openeuler-upgrade-bot`` are considered.
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts.harness.parse_issue import parse_upgrade_issue_request  # noqa: E402
from scripts.lib.issue_router import route_issue  # noqa: E402

TARGET_REPO = "openeuler/openeuler-docker-images"
API_BASE = "https://api.gitcode.com/api/v5"
PREFIX = "【自动升级需求】"
BOT_LOGIN = "openeuler-upgrade-bot"
EMPTY_VALUES = {"（空）", "(空)", ""}
TITLE_RE = re.compile(
    r"^\s*【自动升级需求】\s*upgrade\s+(?P<app>.+?)(?:\s+to\s+\S+)?\s+"
    r"on\s+openEuler(?:\s+(?P<os>\S+))?\s*$",
    re.IGNORECASE,
)


def parse_rows(body: str) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = []
    for line in body.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip() for cell in stripped.strip("|").split("|")]
        if len(cells) < 2:
            continue
        label = cells[0].strip().strip("*").strip()
        value = cells[1].strip()
        if not label or label in {"字段", "值"} or label.startswith(":---"):
            continue
        if value in EMPTY_VALUES:
            continue
        rows.append((label, value))
    return rows


def is_os_label(label: str) -> bool:
    compact = re.sub(r"\s+", " ", label.strip().casefold())
    return bool(
        re.fullmatch(
            r"open\s*euler\s*版本(?:\s*[（(]\s*open\s*euler\s*version\s*[）)])?"
            r"|open\s*euler\s*version",
            compact,
        )
    )


def rewrite(issue: dict[str, object]) -> tuple[str, str]:
    title = str(issue.get("title") or "")
    body = str(issue.get("body") or "")
    match = TITLE_RE.fullmatch(title)
    if match is None:
        raise ValueError(f"title does not match upgrade pattern: {title!r}")
    app = match.group("app").strip()
    title_os = (match.group("os") or "").strip()
    rows = parse_rows(body)
    os_index = next(
        (i for i, (label, _) in enumerate(rows) if is_os_label(label)), None
    )
    if os_index is None:
        if not title_os:
            raise ValueError("no openEuler version in title or body")
        insert_after = next(
            (i for i, (label, _) in enumerate(rows) if label == "软件版本"),
            len(rows) - 1,
        )
        rows.insert(insert_after + 1, ("openEuler 版本", title_os))
    new_title = f"【自动升级需求】upgrade {app} on openEuler"
    new_body = "\n".join(
        [
            "| 字段 | 值 |",
            "| :--- | :--- |",
            *[f"| **{label}** | {value} |" for label, value in rows],
        ]
    )
    route_issue(new_title)
    parsed = parse_upgrade_issue_request(new_title, new_body)
    if str(parsed.get("app", "")).lower() != app.lower():
        raise ValueError(
            f"parser app mismatch: {parsed.get('app')!r} != {app!r}"
        )
    return new_title, new_body


def list_candidates(
    session: requests.Session, *, token: str
) -> list[dict[str, object]]:
    url = f"{API_BASE}/repos/{TARGET_REPO}/issues"
    candidates: list[dict[str, object]] = []
    for page in range(1, 20):
        response = session.get(
            url,
            params={
                "state": "open",
                "per_page": 100,
                "page": page,
                "access_token": token,
            },
            timeout=30,
        )
        response.raise_for_status()
        data = response.json() or []
        if not isinstance(data, list):
            raise SystemExit("Issue list response is not an array")
        for issue in data:
            title = str(issue.get("title") or "")
            if PREFIX not in title or "upgrade openEuler" in title:
                continue
            author = (issue.get("user") or {}).get("login")
            if author != BOT_LOGIN:
                continue
            candidates.append(issue)
        if len(data) < 100:
            break
    return sorted(candidates, key=lambda item: int(item["number"]))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--only", type=int, action="append", default=[])
    parser.add_argument("--show-diff", action="store_true")
    args = parser.parse_args()

    token = str(
        __import__("os").environ.get("GITCODE_ISSUE_TOKEN", "")
    ).strip()
    if not token:
        raise SystemExit("GITCODE_ISSUE_TOKEN is required")
    session = requests.Session()
    candidates = list_candidates(session, token=token)
    if args.only:
        wanted = set(args.only)
        candidates = [i for i in candidates if int(i["number"]) in wanted]
    print(f"scope_count={len(candidates)} apply={args.apply}", flush=True)
    changed = 0
    for issue in candidates:
        number = int(issue["number"])
        old_title = str(issue.get("title") or "")
        old_body = str(issue.get("body") or "")
        try:
            new_title, new_body = rewrite(issue)
        except Exception as error:
            print(f"[SKIP] #{number}: {error}", flush=True)
            continue
        if new_title == old_title and new_body == old_body:
            print(f"[SAME] #{number} {old_title}", flush=True)
            continue
        changed += 1
        print(
            f"[DIFF] #{number} {old_title} -> {new_title}",
            flush=True,
        )
        if args.show_diff:
            print(old_body, flush=True)
            print("---", flush=True)
            print(new_body, flush=True)
        if args.apply:
            response = session.patch(
                f"{API_BASE}/repos/openeuler/issues/{number}",
                json={
                    "repo": "openeuler-docker-images",
                    "title": new_title,
                    "body": new_body,
                    "state": "reopen",
                },
                params={"access_token": token},
                timeout=30,
            )
            if not response.ok:
                print(
                    f"[FAIL] #{number}: {response.status_code} "
                    f"{response.text[:300]}",
                    flush=True,
                )
                continue
            print(f"[UPDATED] #{number}", flush=True)
            time.sleep(0.3)
    print(f"changed_candidates={changed}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
