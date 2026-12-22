#!/usr/bin/env python3
"""汇总各 openEuler 版本 PR/验证结果，生成面向 Issue 与 run summary 的中性文本。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Iterable, Mapping

_STATUS_RANK = {
    "generation-failed": 1,
    "open-pr-exists": 2,
    "target-exists": 2,
    "validation-failed": 3,
    "pr-failed": 4,
    "pr-created": 5,
}


def _status_text(result: Mapping[str, object]) -> str:
    status = str(result.get("status") or "")
    if status == "pr-created":
        pr_url = str(result.get("pr_url") or "").strip()
        return f"已创建 PR（{pr_url}）" if pr_url else "已创建 PR"
    if status == "pr-failed":
        return "创建 PR 失败"
    if status == "validation-failed":
        return "验证未通过，未创建 PR"
    if status == "target-exists":
        return "目标目录已存在，跳过"
    if status == "open-pr-exists":
        return "已有进行中的 PR，跳过"
    if status == "generation-failed":
        return "Dockerfile 生成失败，跳过"
    reason = str(result.get("reason") or "").strip()
    return reason or "未完成"


def load_results(directory: str | Path) -> list[dict[str, object]]:
    """读取目录下的结果 JSON，同一 (app, os_version) 保留信息更完整的一条。"""

    root = Path(directory)
    if not root.is_dir():
        return []
    collected: dict[tuple[str, str], dict[str, object]] = {}
    for path in sorted(root.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict):
            continue
        os_version = str(payload.get("os_version") or "").strip()
        if not os_version:
            continue
        key = (str(payload.get("app") or ""), os_version)
        current = collected.get(key)
        if current is None or _STATUS_RANK.get(
            str(payload.get("status") or ""), 0
        ) >= _STATUS_RANK.get(str(current.get("status") or ""), 0):
            collected[key] = payload
    return sorted(
        collected.values(),
        key=lambda item: (
            str(item.get("app") or ""),
            str(item.get("os_version") or ""),
        ),
        reverse=True,
    )


def render_lines(results: Iterable[Mapping[str, object]]) -> list[str]:
    lines: list[str] = []
    for result in results:
        os_version = str(result.get("os_version") or "").strip()
        if not os_version:
            continue
        lines.append(f"- `{os_version}`：{_status_text(result)}")
    return lines
