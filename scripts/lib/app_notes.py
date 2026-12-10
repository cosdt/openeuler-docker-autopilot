"""每个应用的升级注意点文档（``<KB>/app-notes/<app>.md``）。

Agent 在生成、修复、审计前读取对应文档，把正文注入提示；文档的 YAML front
matter 还可以覆盖该应用的构建预算。文档包含人工沉淀的经验和按版本隔离的
「自动沉淀」章节（Agent 总结后由流水线写回）；与固定 tag 的上游源码冲突时，
仍以上游源码为准。

知识库是独立仓库 ``cosdt/openeuler-docker-images-KonwledgeBase``，workflow 检出到
``KB_DIR``（默认 ``<workspace>/knowledge-base``）。``KB_APP_NOTES_DIR`` 可覆盖
app-notes 目录本身，用于本地测试。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _notes_dir() -> Path:
    """知识库 app-notes 目录。

    ``KB_APP_NOTES_DIR`` 直接指定目录（本地测试/一次性脚本）；
    否则用 ``KB_DIR``（workflow 检出的知识库）下的 ``app-notes``。
    """
    explicit = os.environ.get("KB_APP_NOTES_DIR", "").strip()
    if explicit:
        return Path(explicit)
    base = os.environ.get("KB_DIR", "").strip()
    if base:
        return Path(base) / "app-notes"
    # 知识库未检出时退回旧位置，保证单测与离线脚本仍可运行；
    # workflow 一定会设置 KB_DIR，运行时不会走到这里。
    return PROJECT_ROOT / "config" / "app-notes"


NOTES_DIR = _notes_dir()

# 与 workflow 输入默认值保持一致（prepare 240 / validate 180 / agent 90）。
DEFAULT_GENERATE_TIMEOUT_MINUTES = 90
DEFAULT_BUILD_TIMEOUT_MINUTES = 180
DEFAULT_PREPARE_TIMEOUT_MINUTES = 240
MIN_TIMEOUT_MINUTES = 30
MAX_TIMEOUT_MINUTES = 360


@dataclass(frozen=True)
class AppNotes:
    app: str
    path: Path
    body: str
    build_timeout_minutes: int | None = None
    generate_timeout_minutes: int | None = None
    prepare_timeout_minutes: int | None = None


def notes_path(app: str) -> Path:
    # 惰性求值：同一进程内 workflow 才设置 KB_DIR 也能生效。
    return _notes_dir() / f"{app}.md"


def _timeout(meta: dict, key: str) -> int | None:
    value = meta.get(key)
    if value is None:
        return None
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return None
    return max(MIN_TIMEOUT_MINUTES, min(minutes, MAX_TIMEOUT_MINUTES))


def _split_front_matter(text: str) -> tuple[dict, str]:
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    for index in range(1, len(lines)):
        if lines[index].strip() != "---":
            continue
        try:
            meta = yaml.safe_load("\n".join(lines[1:index])) or {}
        except yaml.YAMLError:
            return {}, text
        return (meta if isinstance(meta, dict) else {}), "\n".join(lines[index + 1:])
    return {}, text


def load(app: str) -> AppNotes | None:
    """读取该应用的注意点文档；不存在时返回 None（不影响主流程）。"""
    path = notes_path(app)
    if not path.is_file():
        return None
    try:
        # utf-8-sig：容忍带 BOM 的文件，否则首行 "---" 匹配失败会丢 front matter。
        text = path.read_text(encoding="utf-8-sig")
    except OSError:
        return None
    meta, body = _split_front_matter(text)
    build = _timeout(meta, "build_timeout_minutes")
    generate = _timeout(meta, "generate_timeout_minutes")
    prepare = _timeout(meta, "prepare_timeout_minutes")
    if prepare is None:
        derived = [
            min(minutes + 60, MAX_TIMEOUT_MINUTES)
            for minutes in (build, generate)
            if minutes is not None
        ]
        if derived:
            prepare = max(derived)
    return AppNotes(
        app=app,
        path=path,
        body=body.strip(),
        build_timeout_minutes=build,
        generate_timeout_minutes=generate,
        prepare_timeout_minutes=prepare,
    )


def render_prompt(notes: AppNotes | None) -> str:
    """把文档正文渲染成提示段落；没有文档时返回空串。"""
    if notes is None or not notes.body:
        return ""
    return (
        "\n\n## App upgrade notes\n\n"
        f"来源知识库 `app-notes/{notes.app}.md`，是本应用历次升级沉淀的经验"
        "（构建耗时、已知坑、必要步骤）。优先遵守；与固定 tag 的上游源码冲突时"
        "以上游源码为准，并把差异写进 `assumptions`。\n\n"
        + notes.body.rstrip()
        + "\n"
    )


def generate_timeout_seconds(notes: AppNotes | None) -> int:
    minutes = (
        notes.generate_timeout_minutes
        if notes is not None and notes.generate_timeout_minutes
        else DEFAULT_GENERATE_TIMEOUT_MINUTES
    )
    return minutes * 60


AUTO_MARKER_PREFIX = "<!-- oe-app-note:auto:"
AUTO_MARKER_END = "<!-- /oe-app-note:auto -->"


def auto_section_marker(version: str, os_version: str) -> str:
    return f"{AUTO_MARKER_PREFIX}{version}/{os_version} -->"


def merge_auto_note(
    text: str,
    *,
    version: str,
    os_version: str,
    note: str,
) -> str:
    """把 Agent 总结的经验合并进文档；只改自动沉淀章节，保留人工内容。

    同一 ``version/os_version`` 的自动章节会原地替换，避免每次重跑都追加重复
    内容；人工正文与 YAML front matter 始终原样保留。
    """
    body = str(note or "").lstrip("\ufeff").strip()
    if not body:
        return text
    if body.startswith("---"):
        raise ValueError("app_note must not contain YAML front matter")

    marker = auto_section_marker(version, os_version)
    section = (
        f"{marker}\n"
        f"## 自动沉淀：{version} / {os_version}\n\n"
        f"{body}\n"
        f"{AUTO_MARKER_END}"
    )
    text = str(text or "")
    if marker in text:
        start = text.index(marker)
        end_marker = text.find(AUTO_MARKER_END, start + len(marker))
        if end_marker >= 0:
            tail = text[end_marker + len(AUTO_MARKER_END):]
        else:
            next_start = text.find(AUTO_MARKER_PREFIX, start + len(marker))
            tail = text[next_start:] if next_start >= 0 else ""
        head = text[:start].rstrip("\n")
        parts = [part for part in (head, section) if part]
        if tail.strip():
            parts.append(tail.strip("\n"))
        return "\n\n".join(parts) + "\n"
    if not text.strip():
        return section + "\n"
    return text.rstrip("\n") + "\n\n" + section + "\n"


def save_note_text(path: Path | None, note: str) -> Path | None:
    """把 Agent 返回的原始 note 暂存到文件，供发布步骤合并；空 note 不落盘。"""
    body = str(note or "").lstrip("\ufeff").strip()
    if path is None or not body:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body + "\n", encoding="utf-8")
    return path


def write_auto_note(
    *,
    app: str,
    version: str,
    os_version: str,
    note: str,
    notes_dir: Path | None = None,
) -> Path | None:
    """写入 ``app-notes/<app>.md``（知识库检出目录）；内容无变化时返回 ``None``。"""
    path = (notes_dir or _notes_dir()) / f"{app}.md"
    existing = ""
    if path.is_file():
        try:
            existing = path.read_text(encoding="utf-8")
        except OSError:
            existing = ""
    merged = merge_auto_note(
        existing,
        version=version,
        os_version=os_version,
        note=note,
    )
    if merged == existing:
        return None
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(merged, encoding="utf-8")
    return path
