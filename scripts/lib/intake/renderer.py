"""Human-readable Issue comments for the common intake layer."""

from __future__ import annotations

from scripts.lib.issue_comment import (
    SCENARIO_NEW_IMAGE,
    SCENARIO_OE_UPGRADE,
    SCENARIO_UPGRADE,
    render_result_comment,
)
from scripts.lib.intake.models import RecognizedRequest, RouteDecision
from scripts.lib.user_messages import humanize_rejection_reason


PENDING_APPROVAL_MARKER = "<!-- oe-autopilot:pending-approval -->"
NEED_INFO_MARKER = "<!-- oe-autopilot:need-info -->"
REQUEST_MARKER_PREFIX = "<!-- oe-autopilot:request:"
REQUEST_MARKER_SUFFIX = " -->"
ACCEPTED_COMMENT_MARKER = "<!-- oe-autopilot:accepted -->"
REJECTED_COMMENT_MARKER = "<!-- oe-autopilot:rejected -->"

_INTENT_LABELS = {
    "upgrade_app": "应用升级",
    "create_image": "新建镜像",
    "upgrade_openeuler": "openEuler 版本升级",
}

_SCENARIO_BY_ROUTE = {
    "new-image": SCENARIO_NEW_IMAGE,
    "version-update": SCENARIO_UPGRADE,
    "oe-upgrade": SCENARIO_OE_UPGRADE,
}
_ROUTE_LABELS = {
    "new-image": "新增镜像",
    "version-update": "应用版本升级",
    "oe-upgrade": "openEuler 版本升级",
    "reject": "无法自动处理",
}
_FIELD_LABELS = {
    "app": "应用名",
    "app_display_name": "应用显示名",
    "version": "版本号",
    "os_version": "openEuler 版本",
    "domain": "领域",
    "source_url": "源码仓库",
    "name": "软件名",
    "scope": "升级范围",
}

_ACCEPTED_COMMENTS = {
    "new-image": "该请求已接纳，自动镜像流水线已经触发。",
    "version-update": "该升级请求已接纳，自动升级流水线已经触发。",
    "oe-upgrade": "该 openEuler 版本升级请求已认领，后续任务请手动派发。",
}


def request_marker(request_id: str) -> str:
    return f"{REQUEST_MARKER_PREFIX}{request_id}{REQUEST_MARKER_SUFFIX}"


def render_accepted_comment(scenario: str) -> str:
    text = _ACCEPTED_COMMENTS.get(scenario, "该请求已接纳，流水线已经触发。")
    return f"{text}\n\n{ACCEPTED_COMMENT_MARKER}"


def _display_os_version(value: object) -> str:
    parts = []
    for part in str(value or "-").split("-"):
        lower = part.lower()
        if lower == "lts":
            parts.append("LTS")
        elif lower.startswith("sp") and lower[2:].isdigit():
            parts.append(lower.upper())
        else:
            parts.append(part)
    return "-".join(parts) or "-"


def _accepted_summary(recognized: RecognizedRequest) -> str:
    target = recognized.target
    app = target.app_display_name or target.app or "-"
    os_version = _display_os_version(target.os_version)
    if recognized.intent == "upgrade_app":
        return (
            f"已受理：将 {app} 镜像基于openEuler {os_version}"
            f"升级到 {target.version or '-'}"
        )
    if recognized.intent == "create_image":
        return (
            f"已受理：将新建 {app} 镜像 {target.version or '-'}，"
            f"基于openEuler {os_version}"
        )
    if recognized.intent == "upgrade_openeuler":
        return f"已受理：将 openEuler 镜像升级到 {os_version}"
    return "已受理：已识别该需求"


def render_pending_approval_comment(
    *,
    recognized: RecognizedRequest,
    decision: RouteDecision,
    request_id: str,
) -> str:
    target = recognized.target
    summary = [
        f"- **已受理**：{_accepted_summary(recognized).removeprefix('已受理：')}",
        f"- **识别场景**：{_INTENT_LABELS.get(recognized.intent, recognized.intent)}",
        f"- **应用**：`{target.app or '-'}`",
        f"- **目标版本**：`{target.version or '-'}`",
        f"- **openEuler 版本**：`{target.os_version or '-'}`",
        f"- **领域**：`{target.domain or '-'}`",
        f"- **源码仓库**：{target.source_url or '-'}",
        f"- **处理场景**：{_ROUTE_LABELS.get(decision.scenario, decision.scenario)}",
        f"- **Request ID**：`{request_id}`",
    ]
    lines = [
        "## 自动处理待维护者确认",
        "",
        "该需求由普通用户提交，识别结果如下：",
        "",
        *summary,
        "",
        "请有权限的维护者在本 Issue 评论中确认：",
        "",
        f"- 确认执行：`/autopilot approve {request_id}`",
        f"- 拒绝执行：`/autopilot reject {request_id} <原因>`",
        f"- 重新识别：`/autopilot recheck {request_id}`",
        "",
        "未确认前不会派发任何流水线。",
        "",
        request_marker(request_id),
        PENDING_APPROVAL_MARKER,
    ]
    return "\n".join(lines)


def render_need_info_comment(
    *,
    recognized: RecognizedRequest | None = None,
    reason: str = "",
    request_id: str = "",
) -> str:
    lines = [
        "## 自动处理需要补充信息",
        "",
        f"- **原因**：{humanize_rejection_reason(reason) if reason else '需求信息不完整'}",
    ]
    if recognized is not None:
        if recognized.missing_fields:
            lines.append(
                "- **缺少字段**："
                + "、".join(
                    _FIELD_LABELS.get(str(field), str(field))
                    for field in recognized.missing_fields
                )
            )
        if recognized.ambiguities:
            lines.append(
                "- **待澄清**："
                + "；".join(
                    str(
                        item.get("question")
                        or _FIELD_LABELS.get(
                            str(item.get("field") or ""),
                            str(item.get("field") or "歧义"),
                        )
                    )
                    for item in recognized.ambiguities
                )
            )
        if recognized.clarification_question:
            lines.append(
                "- **说明**：" + recognized.clarification_question
            )
    if request_id:
        lines.append(f"- **Request ID**：`{request_id}`")
    lines.extend(
        [
            "- **下一步**：请修改 Issue 正文补充信息（第一版暂不解析评论里的自然语言），修改后会在下一轮扫描重新识别。",
            "",
            NEED_INFO_MARKER,
        ]
    )
    return "\n".join(lines)


def render_rejected_comment(reason: str) -> str:
    return "\n".join(
        [
            "## 自动处理未启动",
            "",
            f"- **原因**：{humanize_rejection_reason(reason)}",
            "- **下一步**：请修改 Issue 内容后重新提交。",
            "",
            REJECTED_COMMENT_MARKER,
        ]
    )


def render_duplicate_comment(linked_issue: int, dedupe_key: str = "") -> str:
    lines = [
        "## 检测到重复需求",
        "",
        f"- **已关联 Issue**：#{linked_issue}",
        "- **处理**：同一需求已有活跃任务，本次不重复派发。",
        "",
        REJECTED_COMMENT_MARKER,
    ]
    return "\n".join(lines)


def render_approved_comment(scenario: str) -> str:
    return render_accepted_comment(scenario)


def render_result_comment_for_scenario(
    *,
    scenario: str,
    headline: str,
    status: str,
    **kwargs: object,
) -> str:
    mapped = _SCENARIO_BY_ROUTE.get(scenario, scenario)
    return render_result_comment(
        scenario=mapped,
        headline=headline,
        status=status,
        **kwargs,
    )
