"""Serializable contracts for the common Issue intake layer."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence


class IntakeContractError(ValueError):
    """Raised when an intake model cannot form a valid contract."""


INTENTS = frozenset(
    {"upgrade_app", "create_image", "upgrade_openeuler", "unknown"}
)
ROUTE_SCENARIOS = frozenset(
    {"new-image", "version-update", "oe-upgrade", "reject"}
)
CLAIM_ACTIONS = frozenset(
    {
        "claim",
        "queue",
        "pending_approval",
        "need-info",
        "duplicate",
        "reject",
    }
)
CLAIM_STATES = frozenset(
    {
        "pending_approval",
        "approved",
        "claimed",
        "queued",
        "need-info",
        "rejected",
        "duplicate",
        "dispatched",
        "running",
        "result_written",
        "deferred",
        "failed",
        "ignored",
    }
)


def _text(value: object) -> str:
    return str(value or "").strip()


def _mapping(value: object, field_name: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise IntakeContractError(f"{field_name} must be an object")
    return dict(value)


def _string_list(value: object, field_name: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, (list, tuple)):
        raise IntakeContractError(f"{field_name} must be an array")
    return [_text(item) for item in value if _text(item)]


@dataclass(frozen=True)
class IssueComment:
    id: int = 0
    author: str = ""
    author_role: str = ""
    body: str = ""
    created_at: str = ""

    @classmethod
    def from_mapping(cls, raw: Mapping[str, object]) -> "IssueComment":
        author = raw.get("author")
        if not isinstance(author, Mapping):
            author = raw.get("user")
        if isinstance(author, Mapping):
            author_name = _text(
                author.get("username")
                or author.get("login")
                or author.get("name")
            )
        else:
            author_name = _text(author)
        try:
            comment_id = int(raw.get("id") or 0)
        except (TypeError, ValueError) as error:
            raise IntakeContractError("comment id must be an integer") from error
        return cls(
            id=comment_id,
            author=author_name,
            author_role=_text(raw.get("author_role")),
            body=_text(raw.get("body")),
            created_at=_text(raw.get("created_at")),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "id": self.id,
            "author": self.author,
            "author_role": self.author_role,
            "body": self.body,
            "created_at": self.created_at,
        }


@dataclass(frozen=True)
class IssueEnvelope:
    source: str
    repo: str
    number: int
    title: str
    body: str
    author: str = ""
    author_role: str = ""
    state: str = "open"
    created_at: str = ""
    updated_at: str = ""
    labels: tuple[str, ...] = ()
    comments: tuple[IssueComment, ...] = ()
    linked_prs: tuple[Mapping[str, object], ...] = ()

    @classmethod
    def from_issue(
        cls,
        issue: Mapping[str, object],
        *,
        repo: str,
        comments: Sequence[Mapping[str, object] | IssueComment] = (),
        linked_prs: Sequence[Mapping[str, object]] = (),
        source: str = "gitcode",
    ) -> "IssueEnvelope":
        try:
            number = int(issue.get("number", issue.get("iid", 0)))
        except (TypeError, ValueError) as error:
            raise IntakeContractError("issue number must be a positive integer") from error
        if number <= 0:
            raise IntakeContractError("issue number must be a positive integer")
        parsed_comments: list[IssueComment] = []
        for comment in comments:
            if isinstance(comment, IssueComment):
                parsed_comments.append(comment)
            elif isinstance(comment, Mapping):
                parsed_comments.append(IssueComment.from_mapping(comment))
            else:
                raise IntakeContractError("comment must be an object")
        author = issue.get("author")
        if not isinstance(author, Mapping):
            author = issue.get("user")
        if isinstance(author, Mapping):
            author_name = _text(
                author.get("username")
                or author.get("login")
                or author.get("name")
            )
        else:
            author_name = _text(author)
        labels_raw = issue.get("labels") or []
        if isinstance(labels_raw, str):
            labels_raw = [part.strip() for part in labels_raw.split(",")]
        if not isinstance(labels_raw, (list, tuple)):
            raise IntakeContractError("labels must be an array")
        labels: list[str] = []
        for label in labels_raw:
            if isinstance(label, Mapping):
                text = _text(label.get("name") or label.get("title"))
            else:
                text = _text(label)
            if text:
                labels.append(text)
        return cls(
            source=source,
            repo=repo,
            number=number,
            title=_text(issue.get("title")),
            body=str(issue.get("body") or ""),
            author=author_name,
            author_role=_text(issue.get("author_role")),
            state=_text(issue.get("state") or "open").lower(),
            created_at=_text(issue.get("created_at")),
            updated_at=_text(issue.get("updated_at")),
            labels=tuple(labels),
            comments=tuple(parsed_comments),
            linked_prs=tuple(dict(item) for item in linked_prs),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "source": self.source,
            "repo": self.repo,
            "number": self.number,
            "title": self.title,
            "body": self.body,
            "author": self.author,
            "author_role": self.author_role,
            "state": self.state,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "labels": list(self.labels),
            "comments": [comment.to_dict() for comment in self.comments],
            "linked_prs": [dict(item) for item in self.linked_prs],
        }


@dataclass(frozen=True)
class RequestTarget:
    app: str = ""
    app_display_name: str = ""
    version: str = ""
    os_version: str = ""
    domain: str = ""
    source_url: str = ""
    scope: tuple[str, ...] = ()
    evidence: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.scope and not all(_text(item) == item for item in self.scope):
            raise IntakeContractError("scope entries must be non-empty strings")
        if not isinstance(self.evidence, Mapping):
            raise IntakeContractError("evidence must be an object")

    @classmethod
    def from_mapping(cls, raw: Mapping[str, object]) -> "RequestTarget":
        data = _mapping(raw, "target")
        scope = data.get("scope") or ()
        if isinstance(scope, str):
            scope = tuple(part.strip() for part in scope.split(",") if part.strip())
        elif isinstance(scope, (list, tuple)):
            scope = tuple(_text(part) for part in scope if _text(part))
        else:
            raise IntakeContractError("target.scope must be a string or array")
        evidence = data.get("evidence") or {}
        return cls(
            app=_text(data.get("app")),
            app_display_name=_text(data.get("app_display_name")),
            version=_text(data.get("version")),
            os_version=_text(data.get("os_version")),
            domain=_text(data.get("domain")),
            source_url=_text(data.get("source_url")),
            scope=scope,
            evidence=_mapping(evidence, "target.evidence"),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "app": self.app,
            "app_display_name": self.app_display_name,
            "version": self.version,
            "os_version": self.os_version,
            "domain": self.domain,
            "source_url": self.source_url,
            "scope": list(self.scope),
            "evidence": dict(self.evidence),
        }


@dataclass(frozen=True)
class RecognizedRequest:
    intent: str
    target: RequestTarget
    confidence: float = 1.0
    missing_fields: tuple[str, ...] = ()
    ambiguities: tuple[Mapping[str, object], ...] = ()
    assumptions: tuple[str, ...] = ()
    clarification_question: str = ""
    source: str = "fast_path"
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.intent not in INTENTS:
            raise IntakeContractError(f"unsupported intent: {self.intent!r}")
        try:
            confidence = float(self.confidence)
        except (TypeError, ValueError) as error:
            raise IntakeContractError("confidence must be a number") from error
        if not 0.0 <= confidence <= 1.0:
            raise IntakeContractError("confidence must be between 0 and 1")
        object.__setattr__(self, "confidence", confidence)
        if self.source not in {"fast_path", "agent"}:
            raise IntakeContractError(f"unsupported request source: {self.source!r}")

    @classmethod
    def from_mapping(cls, raw: Mapping[str, object]) -> "RecognizedRequest":
        data = _mapping(raw, "recognized request")
        target = RequestTarget.from_mapping(
            data.get("target") if isinstance(data.get("target"), Mapping) else {}
        )
        ambiguities = data.get("ambiguities") or []
        if not isinstance(ambiguities, (list, tuple)):
            raise IntakeContractError("ambiguities must be an array")
        parsed_ambiguities: list[Mapping[str, object]] = []
        for item in ambiguities:
            parsed_ambiguities.append(_mapping(item, "ambiguity"))
        return cls(
            intent=_text(data.get("intent")),
            target=target,
            confidence=data.get("confidence", 0.0),
            missing_fields=tuple(_string_list(data.get("missing_fields"), "missing_fields")),
            ambiguities=tuple(parsed_ambiguities),
            assumptions=tuple(_string_list(data.get("assumptions"), "assumptions")),
            clarification_question=_text(data.get("clarification_question")),
            source=_text(data.get("source") or "agent"),
            schema_version=int(data.get("schema_version") or 1),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "intent": self.intent,
            "target": self.target.to_dict(),
            "confidence": self.confidence,
            "missing_fields": list(self.missing_fields),
            "ambiguities": [dict(item) for item in self.ambiguities],
            "assumptions": list(self.assumptions),
            "clarification_question": self.clarification_question,
            "source": self.source,
            "schema_version": self.schema_version,
        }

    def to_json(self) -> str:
        return json.dumps(
            self.to_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":")
        )

    @property
    def needs_input(self) -> bool:
        return bool(
            self.intent == "unknown"
            or self.missing_fields
            or self.ambiguities
            or self.confidence < 0.75
        )


@dataclass(frozen=True)
class RouteDecision:
    scenario: str
    executor_workflow: str
    dispatch_inputs: Mapping[str, object]
    dedupe_key: str
    reason: str
    requires_human_approval: bool = False

    def __post_init__(self) -> None:
        if self.scenario not in ROUTE_SCENARIOS:
            raise IntakeContractError(f"unsupported route scenario: {self.scenario!r}")
        if not _text(self.executor_workflow):
            raise IntakeContractError("executor_workflow is required")
        if not isinstance(self.dispatch_inputs, Mapping):
            raise IntakeContractError("dispatch_inputs must be an object")
        if not _text(self.dedupe_key):
            raise IntakeContractError("dedupe_key is required")

    def to_dict(self) -> dict[str, object]:
        return {
            "scenario": self.scenario,
            "executor_workflow": self.executor_workflow,
            "dispatch_inputs": dict(self.dispatch_inputs),
            "dedupe_key": self.dedupe_key,
            "reason": self.reason,
            "requires_human_approval": self.requires_human_approval,
        }

    @classmethod
    def from_mapping(cls, raw: Mapping[str, object]) -> "RouteDecision":
        data = _mapping(raw, "route decision")
        return cls(
            scenario=_text(data.get("scenario")),
            executor_workflow=_text(data.get("executor_workflow")),
            dispatch_inputs=_mapping(data.get("dispatch_inputs"), "dispatch_inputs"),
            dedupe_key=_text(data.get("dedupe_key")),
            reason=_text(data.get("reason")),
            requires_human_approval=bool(data.get("requires_human_approval")),
        )


@dataclass(frozen=True)
class ClaimPlan:
    action: str
    dedupe_key: str
    reason_code: str
    requires_human_approval: bool = False
    user_message: str = ""
    linked_issue: int | None = None
    linked_pr: str = ""
    confidence: float = 1.0

    def __post_init__(self) -> None:
        if self.action not in CLAIM_ACTIONS:
            raise IntakeContractError(f"unsupported claim action: {self.action!r}")
        if not _text(self.dedupe_key):
            raise IntakeContractError("dedupe_key is required")
        if not _text(self.reason_code):
            raise IntakeContractError("reason_code is required")
        try:
            confidence = float(self.confidence)
        except (TypeError, ValueError) as error:
            raise IntakeContractError("confidence must be a number") from error
        if not 0.0 <= confidence <= 1.0:
            raise IntakeContractError("confidence must be between 0 and 1")
        object.__setattr__(self, "confidence", confidence)

    @classmethod
    def from_mapping(cls, raw: Mapping[str, object]) -> "ClaimPlan":
        data = _mapping(raw, "claim plan")
        linked_issue = data.get("linked_issue")
        if linked_issue in (None, ""):
            linked_issue_int = None
        else:
            try:
                linked_issue_int = int(linked_issue)
            except (TypeError, ValueError) as error:
                raise IntakeContractError("linked_issue must be an integer") from error
        return cls(
            action=_text(data.get("action")),
            dedupe_key=_text(data.get("dedupe_key")),
            reason_code=_text(data.get("reason_code")),
            requires_human_approval=bool(data.get("requires_human_approval")),
            user_message=str(data.get("user_message") or ""),
            linked_issue=linked_issue_int,
            linked_pr=_text(data.get("linked_pr")),
            confidence=data.get("confidence", 1.0),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "action": self.action,
            "dedupe_key": self.dedupe_key,
            "reason_code": self.reason_code,
            "requires_human_approval": self.requires_human_approval,
            "user_message": self.user_message,
            "linked_issue": self.linked_issue,
            "linked_pr": self.linked_pr,
            "confidence": self.confidence,
        }


def claim_id_for(issue_number: int, dedupe_key: str) -> str:
    if issue_number <= 0:
        raise IntakeContractError("issue_number must be positive")
    digest = hashlib.sha256(
        f"{issue_number}\0{dedupe_key}".encode("utf-8")
    ).hexdigest()[:20]
    return f"claim-{issue_number}-{digest}"


def request_id_for(recognized: RecognizedRequest) -> str:
    digest = hashlib.sha256(recognized.to_json().encode("utf-8")).hexdigest()[:16]
    return f"req-{digest}"


@dataclass(frozen=True)
class ClaimRecord:
    claim_id: str
    issue_number: int
    dedupe_key: str
    state: str
    scenario: str = ""
    executor_workflow: str = ""
    dispatch_inputs: Mapping[str, object] = field(default_factory=dict)
    recognized: Mapping[str, object] = field(default_factory=dict)
    request_id: str = ""
    lease_owner: str = ""
    lease_expires_at: str = ""
    workflow_run_id: int | None = None
    workflow_run_url: str = ""
    approved_by: str = ""
    approval_comment_id: int | None = None
    created_at: str = ""
    updated_at: str = ""
    history: tuple[Mapping[str, object], ...] = ()

    def __post_init__(self) -> None:
        if self.state not in CLAIM_STATES:
            raise IntakeContractError(f"unsupported claim state: {self.state!r}")
        if self.issue_number <= 0:
            raise IntakeContractError("issue_number must be positive")
        if not _text(self.claim_id):
            raise IntakeContractError("claim_id is required")
        if not _text(self.dedupe_key):
            raise IntakeContractError("dedupe_key is required")

    @classmethod
    def from_mapping(cls, raw: Mapping[str, object]) -> "ClaimRecord":
        data = _mapping(raw, "claim record")
        try:
            issue_number = int(data.get("issue_number", 0))
        except (TypeError, ValueError) as error:
            raise IntakeContractError("issue_number must be an integer") from error
        run_id_raw = data.get("workflow_run_id")
        if run_id_raw in (None, ""):
            run_id = None
        else:
            try:
                run_id = int(run_id_raw)
            except (TypeError, ValueError) as error:
                raise IntakeContractError("workflow_run_id must be an integer") from error
        approval_comment_raw = data.get("approval_comment_id")
        if approval_comment_raw in (None, ""):
            approval_comment_id = None
        else:
            try:
                approval_comment_id = int(approval_comment_raw)
            except (TypeError, ValueError) as error:
                raise IntakeContractError(
                    "approval_comment_id must be an integer"
                ) from error
        history = data.get("history") or []
        if not isinstance(history, (list, tuple)):
            raise IntakeContractError("history must be an array")
        return cls(
            claim_id=_text(data.get("claim_id")),
            issue_number=issue_number,
            dedupe_key=_text(data.get("dedupe_key")),
            state=_text(data.get("state")),
            scenario=_text(data.get("scenario")),
            executor_workflow=_text(data.get("executor_workflow")),
            dispatch_inputs=_mapping(data.get("dispatch_inputs") or {}, "dispatch_inputs"),
            recognized=_mapping(data.get("recognized") or {}, "recognized"),
            request_id=_text(data.get("request_id")),
            lease_owner=_text(data.get("lease_owner")),
            lease_expires_at=_text(data.get("lease_expires_at")),
            workflow_run_id=run_id,
            workflow_run_url=_text(data.get("workflow_run_url")),
            approved_by=_text(data.get("approved_by")),
            approval_comment_id=approval_comment_id,
            created_at=_text(data.get("created_at")),
            updated_at=_text(data.get("updated_at")),
            history=tuple(_mapping(item, "history entry") for item in history),
        )

    def to_dict(self) -> dict[str, object]:
        return {
            "claim_id": self.claim_id,
            "issue_number": self.issue_number,
            "dedupe_key": self.dedupe_key,
            "state": self.state,
            "scenario": self.scenario,
            "executor_workflow": self.executor_workflow,
            "dispatch_inputs": dict(self.dispatch_inputs),
            "recognized": dict(self.recognized),
            "request_id": self.request_id,
            "lease_owner": self.lease_owner,
            "lease_expires_at": self.lease_expires_at,
            "workflow_run_id": self.workflow_run_id,
            "workflow_run_url": self.workflow_run_url,
            "approved_by": self.approved_by,
            "approval_comment_id": self.approval_comment_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "history": [dict(item) for item in self.history],
        }

    def with_state(self, state: str, *, now: str, reason: str = "", **updates: object) -> "ClaimRecord":
        if state not in CLAIM_STATES:
            raise IntakeContractError(f"unsupported claim state: {state!r}")
        base = self.to_dict()
        base.update(updates)
        base["state"] = state
        base["updated_at"] = now
        history = list(self.history)
        entry: dict[str, object] = {"state": state, "at": now}
        if reason:
            entry["reason"] = reason
        history.append(entry)
        base["history"] = history
        return ClaimRecord.from_mapping(base)
