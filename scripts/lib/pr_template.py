"""openEuler 社区官方 PR 正文模板（AI 参与声明 + 功能描述 + 关联 Issue）。"""

from __future__ import annotations

import re
from collections.abc import Sequence

AI_PLATFORM = "openeuler-docker-autopilot / OpenCode"
AI_MODEL = "deepseek-v4.1-flash"
AI_COAUTHOR_TRAILER = f"Co-Authored-By: {AI_MODEL}"
AI_POLICY_LINK = (
    "https://www.openeuler.org/zh/community/ai-coding-assistants/"
)

# 三个场景的结果 PR 共用同一套表格版式，标题文案集中在这里维护。
SCENARIO_LABELS = {
    "new-image": "① 新增镜像",
    "upgrade": "② 应用自动升级",
    "audit": "② 应用审计修复",
    "conda-register": "② conda 版本登记",
    "conda-cases": "② conda 用例补齐",
    "oe-upgrade": "③ openEuler 版本升级",
}


def render_pr_title(
    action: str,
    app: str,
    version: str = "",
    os_version: str = "",
    *,
    install_mode: str = "source",
) -> str:
    """统一的自动 PR 标题：``【自动升级】[kunpeng-install:<mode>] <action> <app> <version> on openEuler <os>``。

    ``action`` 为 ``add``（新增镜像 / 新增版本登记）或 ``upgrade``（升级）；
    ``install_mode`` 为安装方式（默认 ``source``，场景二取 Agent 实际采用的
    ``source`` / ``binary``）；为空时不输出 ``[kunpeng-install:...]`` 标记
    （场景二 conda 登记/用例补齐使用）。
    """

    parts = ["【自动升级】"]
    if install_mode:
        parts.append(f"[kunpeng-install:{install_mode}] ")
    parts.append(f"{action} {app}")
    if version:
        parts.append(f" {version}")
    if os_version:
        parts.append(f" on openEuler {os_version}")
    return "".join(parts)


def render_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[object]],
) -> str:
    """渲染 Markdown 表格；单元格内的换行和竖线会被转义/压平。"""

    def cell(value: object) -> str:
        text = " ".join(str(value if value is not None else "").split())
        return text.replace("|", "\\|")

    lines = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join("---" for _ in headers) + " |",
    ]
    lines.extend(
        "| " + " | ".join(cell(value) for value in row) + " |"
        for row in rows
    )
    return "\n".join(lines)


def render_section(
    title: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[object]],
) -> str:
    """带二级标题的表格小节（``## 概览`` / ``## 变更`` / ``## 验证`` 等）。"""
    return f"## {title}\n\n{render_table(headers, rows)}"


def render_footer(lines: Sequence[str], run_url: str = "") -> str:
    """统一的场景说明 + 运行记录链接引用块。"""
    parts = [f"> {line}" for line in (str(item).strip() for item in lines) if line]
    if run_url:
        parts.append(
            f"> 流水线运行记录：[查看本次 GitHub Actions 运行]({run_url})"
        )
    return "\n>\n".join(parts)


def with_ai_coauthor(message: str) -> str:
    """为提交信息追加与 PR 正文一致的 AI Co-Authored-By trailer。"""
    text = str(message or "").rstrip()
    if re.search(r"(?im)^Co-Authored-By:\s*", text):
        return text
    return f"{text}\n\n{AI_COAUTHOR_TRAILER}"


def render_pr_body(
    description: str,
    *,
    prompt_context: str,
    issue_number: int | None = None,
) -> str:
    """用官方模板包裹场景生成的 PR 描述。"""
    linked = f"fixes #{int(issue_number)}" if issue_number else ""
    lines = [
        "<!-- 感谢您的合入申请! -->",
        "",
        "### 当前PR是否有AI参与:   ",
        "[ ]  否     ",
        "",
        "[x]  是   ",
        f"__1.  AI Agent 平台: {AI_PLATFORM}  ",
        f"__2.  AI 模型: {AI_MODEL}  ",
        "__3.  Prompt上下文:  ",
        "",
        prompt_context.strip(),
        "",
        "",
        f"参考：openEuler社区[《生成式AI工具使用与开源贡献政策》]({AI_POLICY_LINK})",
        "",
        "### PR功能描述:  ",
        "",
        description.strip(),
        "",
    ]
    if linked:
        lines.extend(("### 该PR关联的issue   ", linked, ""))
    return "\n".join(lines)
