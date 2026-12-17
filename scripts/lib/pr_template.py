"""openEuler 社区官方 PR 正文模板（AI 参与声明 + 功能描述 + 关联 Issue）。"""

from __future__ import annotations

import re

AI_PLATFORM = "openeuler-docker-autopilot / OpenCode"
AI_MODEL = "deepseek-v4.1-flash"
AI_COAUTHOR_TRAILER = f"Co-Authored-By: {AI_MODEL}"
AI_POLICY_LINK = (
    "https://www.openeuler.org/zh/community/ai-coding-assistants/"
)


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
        f"__3.  Prompt上下文: {prompt_context}",
        "",
        f"参考：openEuler社区[《生成式AI工具使用与开源贡献政策》]({AI_POLICY_LINK})",
        "",
        "### PR功能描述 / 为什么需要这个合入**:  ",
        "",
        description.strip(),
        "",
        "### 该PR关联的issue   ",
        "*(格式为fixes #<issue号>, 或者resolves #<issue号>)*: " + linked,
        "",
    ]
    return "\n".join(lines)
