"""Policies for GitCode Issue lifecycle: claim, dispatch and finalize."""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from scripts.lib.gitcode_client import GitCodeResource
from scripts.lib.issue_comment import render_result_comment
from scripts.lib.issue_router import (
    ISSUE_TITLE_PREFIXES,
    SCENARIO_NEW_IMAGE,
    SCENARIO_UPGRADE,
)
from scripts.lib.task_spec import TaskSpec
from scripts.lib.user_messages import humanize_rejection_reason


class IssueLifecycleError(RuntimeError):
    """Raised when an Issue cannot be selected or updated safely."""


class IssueOperationForbiddenError(IssueLifecycleError):
    """Raised when the controlled E2E operation is invoked out of scope."""


_SAFE_DYNAMIC_VALUE = re.compile(r"^[A-Za-z0-9._-]+$")
# GitCode 的默认状态名是「待办的」；旧数据 / 自定义流程里也出现过「新建」。
_CLAIMABLE_ISSUE_STATUSES = frozenset({"新建", "待办的"})
# 已认领后可能停留的状态：需求类型用「已接纳」，任务类型没有该状态，用「进行中」。
_CLAIMED_ISSUE_STATUSES = frozenset({"已接纳", "进行中"})
_TASK_ISSUE_TYPE = "任务"
# 不再修改 Issue 状态：用带标记的评论记录认领/拒绝/结果，扫描时据此避免重复认领。
ACCEPTED_COMMENT_MARKER = "<!-- oe-autopilot:accepted -->"
REJECTED_COMMENT_MARKER = "<!-- oe-autopilot:rejected -->"
RESULT_COMMENT_MARKER = "<!-- oe-autopilot:result -->"
PENDING_APPROVAL_COMMENT_MARKER = "<!-- oe-autopilot:pending-approval -->"
SKIPPED_COMMENT_MARKER = "<!-- oe-autopilot:skipped -->"
# 这些软件的升级/新增 Issue 不进入自动流水线，发现后直接评论并关闭 Issue。
SKIPPED_ISSUE_APPS = frozenset({"chromium"})
@dataclass(frozen=True)
class UpgradeRequest:
    """Scenario-two request parsed from one 【自动升级需求】 Issue."""

    app: str
    version: str
    os_version: str
    source_url: str
    evidence: Mapping[str, Any] | None = None
    os_versions: tuple[str, ...] = ()


@dataclass(frozen=True)
class ClaimedRoutedIssue:
    """One claimed auto-upgrade Issue and the scenario chosen for it."""

    number: int
    url: str
    scenario: str
    payload: Any


@dataclass(frozen=True)
class FailureIssueReport:
    task: TaskSpec
    failure_stage: str
    attempt_count: int
    terminal_delivery_error: bool
    architecture_status: Mapping[str, str]
    repair_summaries: tuple[str, ...]
    run_url: str
    artifact_url: str
    suggested_action: str

    def __post_init__(self) -> None:
        if not 0 <= self.attempt_count <= 3:
            raise ValueError("attempt_count must be between 0 and 3")
        if not self.failure_stage.strip():
            raise ValueError("failure_stage is required")
        if set(self.architecture_status) != {"x86_64", "aarch64"}:
            raise ValueError("architecture_status must cover x86_64 and aarch64")
        for field_name in ("run_url", "artifact_url"):
            value = getattr(self, field_name)
            if not value.startswith("https://"):
                raise ValueError(f"{field_name} must be an HTTPS URL")


def _marker(idempotency_key: str) -> str:
    return f"<!-- oe-autopilot-task:{idempotency_key} -->"


def _issue_number(issue: Mapping[str, object]) -> int:
    raw_number = issue.get("number", issue.get("iid"))
    try:
        number = int(raw_number)
    except (TypeError, ValueError) as error:
        raise IssueLifecycleError("Issue has no valid number") from error
    if number <= 0:
        raise IssueLifecycleError("Issue number must be positive")
    return number


def _issue_status(issue: Mapping[str, object]) -> str:
    detail = issue.get("issue_state_detail")
    if isinstance(detail, Mapping):
        title = str(detail.get("title", "")).strip()
        if title:
            return title
    return str(issue.get("issue_state", "")).strip()


def _is_claimable(issue: Mapping[str, object]) -> bool:
    return _issue_status(issue) in _CLAIMABLE_ISSUE_STATUSES


def _issue_type(issue: Mapping[str, object]) -> str:
    detail = issue.get("issue_type_detail")
    if isinstance(detail, Mapping):
        title = str(detail.get("title", "")).strip()
        if title:
            return title
    return str(issue.get("issue_type", "")).strip()


def _issue_url(issue: Mapping[str, object]) -> str:
    return str(
        issue.get("html_url")
        or issue.get("web_url")
        or issue.get("url")
        or ""
    )


def _comment_bodies(
    client: Any, *, target_repo: str, number: int
) -> list[str]:
    lister = getattr(client, "list_issue_comments", None)
    if not callable(lister):
        return []
    try:
        comments = lister(target_repo=target_repo, number=number)
    except Exception as error:
        # Fail closed: callers must not treat a read failure as "no marker".
        raise IssueLifecycleError(
            f"failed to list comments for issue #{number}: {error}"
        ) from error
    if not isinstance(comments, list):
        raise IssueLifecycleError(
            f"comment list for issue #{number} is not an array"
        )
    return [
        str(comment.get("body") or "")
        for comment in comments
        if isinstance(comment, Mapping)
    ]


def _comment_state(bodies: list[str]) -> str:
    text = "\n".join(bodies)
    if REJECTED_COMMENT_MARKER in text:
        return "rejected"
    if RESULT_COMMENT_MARKER in text:
        return "done"
    if ACCEPTED_COMMENT_MARKER in text:
        return "accepted"
    if PENDING_APPROVAL_COMMENT_MARKER in text:
        return "pending"
    return ""


def _load_evidence(path: Path, label: str) -> Mapping[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise IssueLifecycleError(f"{label} evidence is invalid") from error
    if not isinstance(payload, Mapping):
        raise IssueLifecycleError(f"{label} evidence must be an object")
    return payload


def _brief(value: object, *, limit: int = 500) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        return "未记录摘要。"
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


_REPORT_STATUS_LABELS = {
    "completed": "已完成",
    "success": "成功",
    "failed": "失败",
    "approved": "通过",
    "needs_fix": "需要修正",
    "passed": "通过",
    "fixed": "已修复",
    "unknown": "未知",
}
_SEVERITY_LABELS = {
    "blocker": "阻断",
    "critical": "严重",
    "major": "主要",
    "minor": "次要",
    "info": "提示",
    "unknown": "未知",
}
_ROLE_LABELS = {
    "workflow": "工作流",
    "image_creator": "镜像生成",
    "image-creator": "镜像生成",
    "testcase_creator": "测试用例生成",
    "testcase-creator": "测试用例生成",
    "testcase_qa": "测试用例复核",
    "testcase-qa": "测试用例复核",
    "code_fixer": "代码修复",
    "code-fixer": "代码修复",
    "upgrade_auditor": "升级审计",
    "upgrade-fixer": "升级修复",
}
_STAGE_LABELS = {
    "prepare": "准备",
    "arm-replay": "ARM 复现",
    "round-1": "第 1 轮校验",
    "round-2": "第 2 轮校验",
    "round-3": "第 3 轮校验",
    "round-4": "第 4 轮校验",
    "package": "候选封存",
    "delivery": "交付",
}
_FAILURE_STAGE_LABELS = {
    "agent": "AI 生成",
    "scenario_one_precheck": "新增镜像前置检查",
    "native_build": "原生构建",
    "runtime_test": "功能测试",
    "os_identity": "系统版本校验",
    "test_contract": "测试契约校验",
    "format_check": "格式校验",
    "upstream_format": "上游格式校验",
    "dual-arch-test": "双架构测试",
}


def _label(mapping: Mapping[str, str], value: object) -> str:
    raw = str(value or "").strip()
    return mapping.get(raw, raw or "未知")


def _summary_lines(text: str) -> list[str]:
    return [line for line in str(text or "").splitlines() if line.strip()]


def _agent_stage_lines(generation_dir: Path) -> list[str]:
    stage_files = (
        ("image-creator.json", "镜像生成"),
        ("image-creator-precheck-repair.json", "镜像生成预检修复"),
        ("testcase-creator.json", "测试用例生成"),
        (
            "testcase-creator-precheck-repair.json",
            "测试用例生成预检修复",
        ),
        ("testcase-qa-round1.json", "测试用例复核（第 1 轮）"),
        ("testcase-creator-round2.json", "测试用例生成修复"),
        ("testcase-qa-round2.json", "测试用例复核（第 2 轮）"),
    )
    lines: list[str] = []
    for filename, label in stage_files:
        path = generation_dir / filename
        if not path.is_file():
            continue
        report = _load_evidence(path, label)
        if "status" in report:
            status = _label(
                _REPORT_STATUS_LABELS,
                _brief(report.get("status"), limit=40),
            )
        else:
            status = "已完成" if report.get("success") is True else "失败"
        lines.append(
            f"- {label}：{status} — {_brief(report.get('summary'))}"
        )
        issues = report.get("issues")
        if not isinstance(issues, list):
            continue
        for issue in issues[:3]:
            if not isinstance(issue, Mapping):
                continue
            severity = _label(
                _SEVERITY_LABELS,
                _brief(issue.get("severity", "unknown"), limit=30),
            )
            file = _brief(issue.get("file"), limit=180) if issue.get("file") else ""
            location = f"`{file}`：" if file else ""
            lines.append(
                f"  - {severity} — {location}"
                f"{_brief(issue.get('description'))}"
            )
        if len(issues) > 3:
            lines.append(f"  - 其余 {len(issues) - 3} 条问题见验证产物。")
    return lines


def _native_stage_lines(terminal: Mapping[str, object]) -> list[str]:
    architectures = terminal.get("architectures")
    if not isinstance(architectures, Mapping):
        raise IssueLifecycleError("terminal evidence has no architecture reports")
    lines: list[str] = []
    for architecture in ("x86_64", "aarch64"):
        report = architectures.get(architecture)
        if not isinstance(report, Mapping):
            raise IssueLifecycleError(
                f"terminal evidence is missing {architecture} report"
            )
        status = _label(
            _REPORT_STATUS_LABELS,
            _brief(report.get("status", "unknown"), limit=40),
        )
        failed_stage_raw = _brief(report.get("failed_stage"), limit=80)
        failed_stage = _FAILURE_STAGE_LABELS.get(failed_stage_raw, failed_stage_raw)
        failure = _brief(report.get("failure"))
        if report.get("status") == "passed":
            lines.append(f"- 原生 {architecture}：通过。")
        else:
            lines.append(
                f"- 原生 {architecture}：{status}（失败阶段：{failed_stage}）— "
                f"{failure}"
            )
    return lines


def _fixer_stage_lines(evidence_dir: Path) -> list[str]:
    pattern = re.compile(
        r"^fixer-native-[A-Za-z0-9_]+-round(?P<round>[0-9]+)"
        r"(?:-attempt(?P<attempt>[0-9]+))?\.json$"
    )
    def order(path: Path) -> tuple[int, int, str]:
        match = pattern.fullmatch(path.name)
        if match is None:
            return (10_000, 10_000, str(path))
        return (
            int(match.group("round")),
            int(match.group("attempt") or 1),
            str(path),
        )

    paths = sorted(evidence_dir.rglob("fixer-native-*.json"), key=order)
    lines: list[str] = []
    for path in paths:
        match = pattern.fullmatch(path.name)
        if match is None:
            continue
        report = _load_evidence(path, "原生修复")
        round_number = int(match.group("round"))
        attempt = int(match.group("attempt") or 1)
        status = _label(
            _REPORT_STATUS_LABELS,
            _brief(
                report.get("status", "fixed" if report.get("success") else "failed"),
                limit=40,
            ),
        )
        lines.append(
            f"- 修复第 {round_number} 轮，第 {attempt} 次尝试：{status} — "
            f"{_brief(report.get('summary'))}"
        )
        changes = report.get("changes")
        if not isinstance(changes, list):
            continue
        for change in changes[:3]:
            if isinstance(change, Mapping):
                file = _brief(change.get("file"), limit=180) if change.get("file") else ""
                location = f"`{file}` — " if file else ""
                lines.append(
                    f"  - 变更：{location}{_brief(change.get('change'))}"
                )
            else:
                lines.append(f"  - 变更：{_brief(change)}")
    return lines


def _render_prepare_failure_summary(evidence_dir: Path) -> str:
    generation_dir = evidence_dir / "generation-reports"
    failure = _load_evidence(
        generation_dir / "generation-failure.json",
        "generation failure",
    )
    if failure.get("status") != "failed":
        raise IssueLifecycleError("generation failure evidence is not failed")

    stage_lines = _agent_stage_lines(generation_dir)
    failed_stage = _brief(failure.get("stage"), limit=80)
    blockers = (
        f"- 失败角色：{_label(_ROLE_LABELS, _brief(failure.get('role'), limit=80))}。",
        f"- 失败阶段：{_FAILURE_STAGE_LABELS.get(failed_stage, failed_stage)}。",
        f"- 错误信息：{_brief(failure.get('error'))}",
    )
    return "\n".join(
        (
            "#### 阶段摘要",
            "",
            *(stage_lines or ["- 未记录任何已完成的阶段报告。"]),
            "",
            "#### 阻塞原因",
            "",
            *blockers,
        )
    )


_PIPELINE_STATUS_KEYS = (
    "prepare",
    "arm-replay",
    "round-1",
    "round-2",
    "round-3",
    "round-4",
    "package",
    "delivery",
)
_PIPELINE_STATUS_TERMINAL_KEYS = (
    "terminal1",
    "terminal2",
    "terminal3",
    "terminal4",
)
_TERMINAL_REASON_LABELS = {
    "native-repair-budget-exhausted": "原生修复轮次已用尽",
    "target-contract-repair-exhausted": "目标仓库契约修复轮次已用尽",
}
_PIPELINE_STATUS_RESULTS = {
    "success": "成功",
    "failure": "失败",
    "skipped": "未执行",
    "cancelled": "已取消",
    "timed_out": "超时",
}


def _pipeline_status_fallback(text: str) -> str | None:
    """把 workflow 拼的 ``prepare=failure, round-1=skipped, …`` 状态串转成可读说明。

    这类状态串原本是传给 ``--failure-summary`` 的内部状态，不是给人看的证据；
    是这种机器格式时返回排版后的说明，否则返回 None（调用方仍按原文渲染）。
    """
    raw = " ".join(str(text or "").split())
    if not raw:
        return None
    known = set(_PIPELINE_STATUS_KEYS) | set(_PIPELINE_STATUS_TERMINAL_KEYS)
    stages: list[tuple[str, str]] = []
    for chunk in raw.split(","):
        key, separator, value = chunk.partition("=")
        key, value = key.strip(), value.strip()
        if not separator or key not in known:
            return None
        if key in _PIPELINE_STATUS_KEYS:
            stages.append((key, value))
    if not any(key == "prepare" for key, _ in stages):
        return None

    readable = "，".join(
        f"{_STAGE_LABELS.get(key, key)} {_PIPELINE_STATUS_RESULTS.get(value, value or '未知')}"
        for key, value in stages
    )
    failed = [key for key, value in stages if value == "failure"]
    lines = [
        "未获取到需要人工处理的阶段证据（缺少生成 / 收敛报告），"
        "失败发生在生成阶段报告之前（例如准备阶段在 Runner 初始化时失败），"
        "无法列出阶段报告与阻塞原因。",
        "",
        f"- 流水线状态：{readable}",
    ]
    if failed:
        lines.append(
            "- 失败阶段：" + "、".join(f"`{_STAGE_LABELS.get(key, key)}`" for key in failed)
        )
    lines.append("- 请打开本次工作流运行日志定位具体失败步骤。")
    return "\n".join(lines)


def render_needs_human_summary(evidence_dir: Path) -> str:
    """Render one concise, auditable terminal report from sealed evidence."""

    evidence_dir = Path(evidence_dir)
    if (evidence_dir / "generation-reports" / "generation-failure.json").is_file():
        return _render_prepare_failure_summary(evidence_dir)

    decision_dir = evidence_dir / "decision" / "agents"
    terminal = _load_evidence(
        decision_dir / "convergence-report.json",
        "convergence report",
    )
    if terminal.get("status") != "needs-human-review":
        raise IssueLifecycleError(
            "convergence report is not a needs-human-review terminal"
        )

    stage_lines = _agent_stage_lines(evidence_dir / "generation")
    stage_lines.extend(_native_stage_lines(terminal))
    stage_lines.extend(_fixer_stage_lines(evidence_dir))

    terminal_reason = _brief(terminal.get("reason"), limit=100)
    terminal_reason_text = _TERMINAL_REASON_LABELS.get(
        terminal_reason, terminal_reason
    )
    blockers: list[str] = [
        f"- 终止原因：{terminal_reason_text}。",
        f"- 自动修复尝试次数：`{terminal.get('repair_attempts', '未知')}`。",
    ]

    architectures = terminal["architectures"]
    for architecture in ("x86_64", "aarch64"):
        report = architectures[architecture]
        if isinstance(report, Mapping) and report.get("status") != "passed":
            failed_stage_raw = _brief(report.get("failed_stage"), limit=80)
            failed_stage = _FAILURE_STAGE_LABELS.get(failed_stage_raw, failed_stage_raw)
            blockers.append(
                f"- **{architecture} 失败阶段：{failed_stage}**："
                f"{_brief(report.get('failure'))}"
            )
    gate = terminal.get("gate")
    if isinstance(gate, Mapping):
        findings = gate.get("findings")
        if isinstance(findings, list):
            for finding in findings[:3]:
                if isinstance(finding, Mapping):
                    blockers.append(
                        f"- **门禁校验**：{_brief(finding.get('message'))}"
                    )

    return "\n".join(
        (
            "#### 阶段摘要",
            "",
            *(stage_lines or ["- 未记录任何阶段报告。"]),
            "",
            "#### 阻塞原因",
            "",
            *blockers,
        )
    )


def scenario_one_workflow_inputs(
    task: TaskSpec,
    issue_number: int,
) -> dict[str, str]:
    return {
        "operation": "scenario_one",
        "app": task.app,
        "version": task.version,
        "os_version": task.os_version,
        "domain": task.domain,
        "source_url": task.source_url,
        "source_run_id": f"issue:{issue_number}",
    }


def upgrade_workflow_inputs(
    request: UpgradeRequest,
    issue_number: int,
) -> dict[str, str]:
    # source_url may be empty: upgrade_scan.py falls back to config/upgrade-apps.yml.
    # os_version 同时约束 conda 段与 docker 目标目录（缺省时 docker 才回落到
    # 仓库里该应用最新的 os 目录）。evidence carries the Issue-provided upstream
    # evidence payload for the scan and the generation prompt.
    inputs = {
        "app": request.app,
        "version": request.version,
        "os_version": request.os_version,
        "source_url": request.source_url,
        "source_issue": str(issue_number),
    }
    if request.evidence:
        inputs["evidence"] = json.dumps(
            request.evidence,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    if request.os_versions:
        inputs["os_versions"] = json.dumps(
            list(request.os_versions),
            ensure_ascii=False,
            separators=(",", ":"),
        )
    return inputs


def _issue_app(scenario: str, payload: Any) -> str:
    """提取 Issue 对应的应用名；openEuler 版本升级任务没有单一应用。"""

    if scenario not in {SCENARIO_NEW_IMAGE, SCENARIO_UPGRADE}:
        return ""
    raw = getattr(payload, "app", None)
    if raw is None and isinstance(payload, Mapping):
        raw = payload.get("app")
    return str(raw or "").strip().lower()


def _skip_issue(
    *,
    client: Any,
    target_repo: str,
    issue: Mapping[str, object],
    app: str,
) -> None:
    """对跳过列表中的软件评论说明原因并直接关闭 Issue。"""

    number = _issue_number(issue)
    title = str(issue.get("title") or "").strip()
    body = str(issue.get("body") or "")
    if not title or "body" not in issue:
        full = client.get_issue(target_repo=target_repo, number=number)
        title = str(full.get("title") or title).strip()
        body = str(full.get("body") or body)
    client.create_issue_comment(
        target_repo=target_repo,
        number=number,
        body=(
            "## 自动处理已跳过\n\n"
            f"- **原因**：`{app}` 在当前自动升级跳过列表中，本次任务不再执行。\n"
            "- **下一步**：该 Issue 已自动关闭；如需处理请人工跟进。\n\n"
            f"{SKIPPED_COMMENT_MARKER}"
        ),
    )
    client.update_issue(
        target_repo=target_repo,
        number=number,
        title=title,
        body=body,
        state="closed",
    )


def _reject_issue(
    *,
    client: Any,
    target_repo: str,
    issue: Mapping[str, object],
    reason: str,
) -> None:
    client.create_issue_comment(
        target_repo=target_repo,
        number=_issue_number(issue),
        body=(
            "## 自动处理未启动\n\n"
            f"- **原因**：{humanize_rejection_reason(reason)}\n"
            "- **下一步**：按原因修正标题或正文后重新提交。\n\n"
            f"{REJECTED_COMMENT_MARKER}"
        ),
    )


def _select_routed_issue(
    issues: list[Mapping[str, object]],
    route: Callable[[Mapping[str, object]], tuple[str, Any]],
    comments_by_number: Mapping[int, list[str]] | None = None,
) -> Mapping[str, object] | None:
    """Pick the first claimable routed Issue, honouring same app+version queueing.

    Only upgrade Issues whose (app, version) is already in progress are queued;
    the same app with a different version may be claimed concurrently.
    Comment markers replace Issue status updates: accepted/rejected/result
    comments make an Issue non-claimable on later scans.
    """

    comment_map = comments_by_number or {}

    def comment_state(issue: Mapping[str, object]) -> str:
        try:
            number = _issue_number(issue)
        except IssueLifecycleError:
            return ""
        return _comment_state(comment_map.get(number, []))

    busy_upgrades = set()
    for issue in issues:
        state = comment_state(issue)
        if (
            _issue_status(issue) not in _CLAIMED_ISSUE_STATUSES
            and state != "accepted"
        ):
            continue
        try:
            scenario, payload = route(issue)
        except ValueError:
            continue
        if scenario == SCENARIO_UPGRADE and getattr(payload, "app", None):
            busy_upgrades.add(_upgrade_key(payload))
    for issue in issues:
        if not _is_claimable(issue) or comment_state(issue):
            continue
        try:
            scenario, payload = route(issue)
        except ValueError:
            # 无法路由的 Issue 也要认领，交给认领流程回帖说明原因。
            return issue
        if (
            scenario == SCENARIO_UPGRADE
            and _upgrade_key(payload) in busy_upgrades
        ):
            continue
        return issue
    return None


def _upgrade_key(payload: Any) -> tuple[str, str]:
    """Return the (app, version) queueing key for an upgrade payload."""

    app = getattr(payload, "app", None)
    version = getattr(payload, "version", None)
    return (str(app or ""), str(version or ""))


def claim_routed_issue(
    *,
    client: Any,
    target_repo: str,
    issue_number: int | None,
    route: Callable[[Mapping[str, object]], tuple[str, Any]],
    dispatch: Callable[[str, Any, int], None],
    accepted_comments: Mapping[str, str],
) -> ClaimedRoutedIssue | None:
    """Claim one ``【自动升级需求】`` or ``【新建镜像需求】`` Issue and dispatch its scenario."""

    if issue_number is None:
        issues: list[Mapping[str, object]] = []
        seen_issue_keys: set[object] = set()
        for prefix in ISSUE_TITLE_PREFIXES:
            for candidate in client.list_issues(
                target_repo=target_repo,
                state="open",
                search=prefix,
            ):
                try:
                    issue_key: object = _issue_number(candidate)
                except IssueLifecycleError:
                    issue_key = id(candidate)
                if issue_key in seen_issue_keys:
                    continue
                seen_issue_keys.add(issue_key)
                issues.append(candidate)
        comments_by_number: dict[int, list[str]] = {}
        for candidate in issues:
            if _issue_status(candidate) not in (
                _CLAIMABLE_ISSUE_STATUSES | _CLAIMED_ISSUE_STATUSES
            ):
                continue
            try:
                candidate_number = _issue_number(candidate)
            except IssueLifecycleError:
                continue
            note_count = candidate.get("user_notes_count")
            if isinstance(note_count, int) and note_count <= 1:
                # 只有欢迎评论的新 Issue 不需要查评论；省下 GitCode 评论接口配额。
                comments_by_number[candidate_number] = []
                continue
            comments_by_number[candidate_number] = _comment_bodies(
                client, target_repo=target_repo, number=candidate_number
            )
        issue = _select_routed_issue(
            issues, route, comments_by_number=comments_by_number
        )
        if issue is None:
            return None
    else:
        issue = client.get_issue(
            target_repo=target_repo,
            number=issue_number,
        )
    if str(issue.get("state", "")).lower() not in {"open", "opened"}:
        return None
    if not _is_claimable(issue):
        return None

    number = _issue_number(issue)
    if _comment_state(
        _comment_bodies(client, target_repo=target_repo, number=number)
    ):
        return None
    try:
        scenario, payload = route(issue)
    except ValueError as error:
        _reject_issue(
            client=client,
            target_repo=target_repo,
            issue=issue,
            reason=str(error),
        )
        return None
    app = _issue_app(scenario, payload)
    if app in SKIPPED_ISSUE_APPS:
        _skip_issue(
            client=client,
            target_repo=target_repo,
            issue=issue,
            app=app,
        )
        return None

    try:
        dispatch(scenario, payload, number)
    except Exception as error:
        raise IssueLifecycleError(f"workflow dispatch failed: {error}") from error

    comment = accepted_comments[scenario]
    if ACCEPTED_COMMENT_MARKER not in comment:
        comment = f"{comment.rstrip()}\n\n{ACCEPTED_COMMENT_MARKER}"
    client.create_issue_comment(
        target_repo=target_repo,
        number=number,
        body=comment,
    )
    return ClaimedRoutedIssue(
        number=number,
        url=_issue_url(issue),
        scenario=scenario,
        payload=payload,
    )


def _open_docker_pull_request(
    *,
    client: Any,
    target_repo: str,
    issue_number: int,
) -> str:
    """Return the URL of one open Pull Request linked to the Issue, if any.

    The Issue lives in the docker target repository, so any Pull Request linked
    to it is a docker PR. Closed-unmerged PRs are ignored: they no longer hold
    the Issue open.
    """

    lookup = getattr(client, "list_issue_pull_requests", None)
    if lookup is None:
        return ""
    for pull in lookup(target_repo=target_repo, number=issue_number):
        if str(pull.get("state", "")).lower() in {"open", "opened"}:
            return str(pull.get("url", "") or "")
    return ""


def _finalize_issue(
    *,
    client: Any,
    target_repo: str,
    issue_number: int,
    outcome: str,
    run_url: str,
    scenario: str,
    pr_url: str = "",
    summary: str = "",
    failure_summary: str = "",
    failure_evidence_dir: Path | None = None,
    pipeline_label: str = "自动镜像流水线",
    require_pr_on_success: bool = True,
) -> Any | None:
    """Write one terminal pipeline result back to its source Issue."""

    if outcome not in {"success", "failure", "needs-human-review"}:
        raise ValueError(
            "outcome must be success, failure or needs-human-review"
        )
    if not run_url.startswith("https://"):
        raise ValueError("run_url must be an HTTPS URL")
    if (
        outcome == "success"
        and require_pr_on_success
        and not pr_url.startswith("https://")
    ):
        raise ValueError("successful outcome requires an HTTPS PR URL")

    issue = client.get_issue(
        target_repo=target_repo,
        number=issue_number,
    )
    # 已经关闭的 Issue 不再改写：重复收口（含手动 finalize 传入已合入 PR）是空操作。
    if str(issue.get("state", "")).strip().lower() in {"closed", "close"}:
        return None
    # 不再修改 Issue 状态，也不由流水线关闭 Issue：PR 在创建时关联 Issue，
    # 合入后由 GitCode 自动关闭；本流程只回写结果评论。
    pending_pr_url = ""
    if outcome == "success":
        pending_pr_url = pr_url or _open_docker_pull_request(
            client=client,
            target_repo=target_repo,
            issue_number=issue_number,
        )
    if outcome == "success":
        if pending_pr_url:
            headline = (
                f"{pipeline_label}已生成 PR，Issue 保持打开，"
                "PR 合入后自动关闭。"
            )
            status = "✅ 已生成 PR（等待合入后自动关闭）"
        else:
            headline = f"{pipeline_label}已完成。"
            status = "✅ 已完成"
        comment = render_result_comment(
            scenario=scenario,
            headline=headline,
            status=status,
            run_url=run_url,
            pr_url=pending_pr_url,
            summary_lines=_summary_lines(summary),
        )
    elif outcome == "needs-human-review":
        evidence_summary = ""
        if failure_evidence_dir is not None:
            try:
                evidence_summary = render_needs_human_summary(failure_evidence_dir)
            except IssueLifecycleError:
                if not failure_summary.strip():
                    raise
        if not evidence_summary.strip():
            readable = _pipeline_status_fallback(failure_summary)
            evidence_summary = readable if readable is not None else failure_summary
        if not evidence_summary.strip():
            raise IssueLifecycleError(
                "needs-human-review requires terminal failure evidence"
            )
        comment = render_result_comment(
            scenario=scenario,
            headline=f"需要人工处理：{pipeline_label}任务未完成，请查看失败摘要。",
            status="🧑‍💻 待人工处理",
            run_url=run_url,
            evidence=evidence_summary,
        )
    else:
        headline = f"{pipeline_label}未完成，需要人工处理。"
        display_failure = failure_summary
        if (
            failure_summary.strip()
            and _pipeline_status_fallback(failure_summary) is not None
        ):
            # 不把 prepare=success/round-1=failure 之类的内部状态串展示给 Issue 读者；
            # 正常情况下 workflow 已收集最后一轮失败日志，这里是兜底。
            display_failure = "流水线执行失败，请打开工作流运行日志查看失败原因。"
        comment = render_result_comment(
            scenario=scenario,
            headline=headline,
            status="⚠️ 需要人工处理",
            run_url=run_url,
            summary_lines=_summary_lines(summary),
            failure_summary=display_failure,
        )
    client.create_issue_comment(
        target_repo=target_repo,
        number=issue_number,
        body=f"{comment.rstrip()}\n\n{RESULT_COMMENT_MARKER}",
    )
    return None


def finalize_new_image_issue(
    *,
    client: Any,
    target_repo: str,
    issue_number: int,
    outcome: str,
    run_url: str,
    pr_url: str = "",
    summary: str = "",
    failure_summary: str = "",
    failure_evidence_dir: Path | None = None,
) -> Any | None:
    """Write the terminal scenario-one result back to its source Issue."""

    return _finalize_issue(
        client=client,
        target_repo=target_repo,
        issue_number=issue_number,
        outcome=outcome,
        run_url=run_url,
        scenario=SCENARIO_NEW_IMAGE,
        pr_url=pr_url,
        summary=summary,
        failure_summary=failure_summary,
        failure_evidence_dir=failure_evidence_dir,
    )


def finalize_upgrade_issue(
    *,
    client: Any,
    target_repo: str,
    issue_number: int,
    outcome: str,
    run_url: str,
    pr_url: str = "",
    summary: str = "",
    failure_summary: str = "",
) -> Any | None:
    """Write the terminal scenario-two result back to its source Issue.

    Upgrade runs may legitimately end without a PR (for example an audit-only
    round), so a successful outcome does not require a PR URL.
    """

    return _finalize_issue(
        client=client,
        target_repo=target_repo,
        issue_number=issue_number,
        outcome=outcome,
        run_url=run_url,
        scenario=SCENARIO_UPGRADE,
        pr_url=pr_url,
        summary=summary,
        failure_summary=failure_summary,
        pipeline_label="自动升级流水线",
        require_pr_on_success=False,
    )


def dispatch_github_workflow(
    *,
    github_token: str,
    github_repository: str,
    workflow: str,
    ref: str,
    inputs: Mapping[str, str],
    open_url: Callable[..., Any] = urllib.request.urlopen,
) -> None:
    """Dispatch a workflow through the GitHub REST API without exposing its token."""

    if not github_token:
        raise IssueLifecycleError("GITHUB_TOKEN is required")
    url = (
        f"https://api.github.com/repos/{github_repository}"
        f"/actions/workflows/{workflow}/dispatches"
    )
    request = urllib.request.Request(
        url,
        data=json.dumps({"ref": ref, "inputs": dict(inputs)}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {github_token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
        method="POST",
    )
    try:
        with open_url(request, timeout=30) as response:
            status = int(getattr(response, "status", 204))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        raise IssueLifecycleError(
            f"workflow dispatch failed: HTTP {error.code}: {detail}"
        ) from error
    except urllib.error.URLError as error:
        raise IssueLifecycleError(
            f"workflow dispatch failed: {error.reason}"
        ) from error
    if status != 204:
        raise IssueLifecycleError(f"workflow dispatch failed: HTTP {status}")


def _default_title(report: FailureIssueReport) -> str:
    return (
        f"【自动处理失败】{report.task.app} {report.task.version} "
        f"（openEuler {report.task.os_version}）"
    )


def _architecture_status_text(value: object) -> str:
    text = str(value or "").strip()
    if text == "passed":
        return "通过"
    if text.startswith("failed"):
        remainder = text[len("failed") :].lstrip(":： ")
        return "失败" + (f"：{remainder}" if remainder else "")
    return text or "未知"


def _render_body(report: FailureIssueReport, idempotency_key: str) -> str:
    task = report.task
    architecture_lines = "\n".join(
        f"- {arch}：{_architecture_status_text(report.architecture_status[arch])}"
        for arch in ("x86_64", "aarch64")
    )
    repair_lines = "\n".join(
        f"- {summary}" for summary in report.repair_summaries
    )
    if not repair_lines:
        repair_lines = "- 没有可执行的自动修复。"
    scenario_labels = {
        "new-image": "新增镜像",
        "version-update": "应用版本升级",
        "oe-upgrade": "openEuler 版本升级",
        "test-script": "功能测试脚本补齐",
    }
    app_path = task.mdu_path or f"{task.domain}/{task.app}"
    architectures = "、".join(f"`{value}`" for value in task.architectures)
    task_lines = [
        f"- 应用：`{app_path}`",
        f"- 版本：`{task.version}`",
        f"- openEuler：`{task.os_version}`",
        f"- 场景：{scenario_labels.get(task.scenario, task.scenario)}",
    ]
    if task.source_url:
        task_lines.append(f"- 上游源码：{task.source_url}")
    if task.derive_from:
        task_lines.append(f"- 派生自：`{task.derive_from}`")
    if task.architectures:
        task_lines.append(f"- 目标架构：{architectures}")
    stage_raw = str(report.failure_stage)
    stage_text = _FAILURE_STAGE_LABELS.get(stage_raw, stage_raw)
    return "\n".join(
        (
            _marker(idempotency_key),
            "",
            "## 自动处理已终止，需要人工处理",
            "",
            f"- 失败阶段：{stage_text}",
            f"- 自动修复尝试次数：{report.attempt_count}/3",
            f"- 流水线运行记录：{report.run_url}",
            f"- 诊断产物：{report.artifact_url}",
            "",
            "## 任务信息",
            "",
            *task_lines,
            "",
            "## 原生架构状态",
            "",
            architecture_lines,
            "",
            "## 自动修复摘要",
            "",
            repair_lines,
            "",
            "## 建议的人工处理步骤",
            "",
            report.suggested_action,
        )
    )


def _existing_issue(
    client: Any,
    *,
    target_repo: str,
    idempotency_key: str,
) -> Mapping[str, object] | None:
    marker = _marker(idempotency_key)
    issues = client.list_issues(
        target_repo=target_repo,
        state="all",
        search=idempotency_key,
    )
    matches = [
        issue
        for issue in issues
        if marker in str(issue.get("body", ""))
    ]
    if len(matches) > 1:
        raise IssueLifecycleError(
            f"multiple Issues contain idempotency marker {idempotency_key}"
        )
    return matches[0] if matches else None


def report_terminal_failure(
    *,
    client: Any,
    target_repo: str,
    report: FailureIssueReport,
    successful: bool,
    idempotency_key: str | None = None,
    title: str | None = None,
    create_if_missing: bool = True,
) -> GitCodeResource | Any | None:
    """Create or update one terminal failure Issue.

    Ordinary failures are silent until all three repair attempts have failed.
    A non-recoverable delivery error can report earlier.
    """

    if successful:
        return None
    if report.attempt_count < 3 and not report.terminal_delivery_error:
        return None

    key = idempotency_key or report.task.task_id
    issue_title = title or _default_title(report)
    body = _render_body(report, key)
    existing = _existing_issue(
        client,
        target_repo=target_repo,
        idempotency_key=key,
    )
    if existing is None:
        if not create_if_missing:
            raise IssueLifecycleError(
                "new Issue is not visible for the idempotent update; "
                "refusing to create a duplicate"
            )
        return client.create_issue(
            target_repo=target_repo,
            title=issue_title,
            body=body,
            labels="needs-human-review",
        )

    raw_number = existing.get("number")
    if raw_number is None:
        raw_number = existing.get("iid")
    try:
        number = int(raw_number)
    except (TypeError, ValueError) as error:
        raise IssueLifecycleError("existing Issue has no valid number") from error
    return client.update_issue(
        target_repo=target_repo,
        number=number,
        title=issue_title,
        body=body,
        state="open",
        labels="needs-human-review",
    )


def run_controlled_issue_probe(
    *,
    client: Any,
    target_repo: str,
    task: TaskSpec,
    environment: str,
    operation: str,
    github_run_id: str,
    github_run_url: str,
    failure_stage: str,
) -> GitCodeResource | Any:
    """Run the explicit test-only create/update/comment/close contract probe."""

    if environment != "test" or operation != "failure_issue_contract_test":
        raise IssueOperationForbiddenError(
            "controlled Issue probe requires the explicit test operation"
        )
    if not _SAFE_DYNAMIC_VALUE.fullmatch(github_run_id):
        raise ValueError("github_run_id contains unsafe characters")
    if not _SAFE_DYNAMIC_VALUE.fullmatch(failure_stage):
        raise ValueError("failure_stage contains unsafe characters")

    key = f"e2e-{task.task_id}-run-{github_run_id}"
    title = (
        f"[E2E TEST] {task.app.capitalize()} {task.version} "
        f"{failure_stage} final failure - run {github_run_id}"
    )
    report = FailureIssueReport(
        task=task,
        failure_stage=failure_stage,
        attempt_count=3,
        terminal_delivery_error=False,
        architecture_status={
            "x86_64": "passed (controlled probe)",
            "aarch64": "failed (controlled probe)",
        },
        repair_summaries=(
            "round 1: controlled retry recorded",
            "round 2: controlled retry recorded",
            "round 3: controlled terminal failure recorded",
        ),
        run_url=github_run_url,
        artifact_url=github_run_url,
        suggested_action="No human action is required for this E2E probe.",
    )

    created = report_terminal_failure(
        client=client,
        target_repo=target_repo,
        report=report,
        successful=False,
        idempotency_key=key,
        title=title,
    )
    updated = report_terminal_failure(
        client=client,
        target_repo=target_repo,
        report=report,
        successful=False,
        idempotency_key=key,
        title=title,
        create_if_missing=False,
    )
    if created is None or updated is None:
        raise IssueLifecycleError("controlled Issue probe did not create an Issue")

    client.create_issue_comment(
        target_repo=target_repo,
        number=updated.number,
        body=(
            "E2E contract verified: creation and idempotent update both "
            "succeeded. Closing this controlled probe."
        ),
    )
    closed_body = (
        f"{_render_body(report, key)}\n\n"
        "## E2E contract result\n\n"
        "The controlled Issue was closed automatically after create, update, "
        "comment and idempotency checks passed."
    )
    return client.update_issue(
        target_repo=target_repo,
        number=updated.number,
        title=title,
        body=closed_body,
        state="closed",
        labels="needs-human-review",
    )
