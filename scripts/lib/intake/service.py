"""Stateful Issue intake scan: recognize, approve, claim and dispatch."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable, Mapping, Sequence  # noqa: F401

from scripts.lib.intake.approval import (
    ApprovalConfig,
    find_approval_decision,
)
from scripts.lib.intake.claim_store import (
    ClaimAlreadyExistsError,
    ClaimConflictError,
    ClaimStore,
    ClaimStoreError,
    StoredClaim,
)
from scripts.lib.intake.fast_parser import FastParseError, try_fast_parse
from scripts.lib.intake.models import (
    ClaimPlan,
    ClaimRecord,
    IntakeContractError,
    IssueComment,
    IssueEnvelope,
    RecognizedRequest,
    RouteDecision,
    claim_id_for,
    request_id_for,
)
from scripts.lib.intake.registry import RegistrySnapshot
from scripts.lib.intake.renderer import (
    ACCEPTED_COMMENT_MARKER,
    NEED_INFO_MARKER,
    PENDING_APPROVAL_MARKER,
    REJECTED_COMMENT_MARKER,
    render_accepted_comment,
    render_duplicate_comment,
    render_need_info_comment,
    render_pending_approval_comment,
    render_rejected_comment,
)
from scripts.lib.intake.router import RouteError, RoutePolicy, route_request


TERMINAL_CLAIM_STATES = frozenset(
    {
        "dispatched",
        "running",
        "result_written",
        "rejected",
        "duplicate",
    }
)
ACTIVE_CLAIM_STATES = frozenset(
    {
        "pending_approval",
        "approved",
        "claimed",
        "queued",
        "dispatched",
        "running",
    }
)
LEGACY_COMMENT_MARKERS = (
    ACCEPTED_COMMENT_MARKER,
    REJECTED_COMMENT_MARKER,
    PENDING_APPROVAL_MARKER,
    "<!-- oe-autopilot:result -->",
    "<!-- oe-autopilot:skipped -->",
)
LEGACY_COMMENT_TEXT = (
    "自动升级流水线已经触发",
    "自动镜像流水线已经触发",
    "自动升级流水线已生成 PR",
    "自动镜像流水线已生成 PR",
    "升级请求已接纳",
    "自动处理待维护者确认",
    "自动处理未启动",
)


class IntakeScanError(RuntimeError):
    """Raised when a read failure must abort work rather than guess."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(moment: datetime) -> str:
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class ScanSummary:
    processed: int = 0
    dispatched: list[dict[str, object]] = field(default_factory=list)
    pending_approval: list[dict[str, object]] = field(default_factory=list)
    need_info: list[dict[str, object]] = field(default_factory=list)
    rejected: list[dict[str, object]] = field(default_factory=list)
    duplicates: list[dict[str, object]] = field(default_factory=list)
    skipped: list[dict[str, object]] = field(default_factory=list)
    errors: list[dict[str, object]] = field(default_factory=list)
    claims: list[dict[str, object]] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "processed": self.processed,
            "dispatched": self.dispatched,
            "pending_approval": self.pending_approval,
            "need_info": self.need_info,
            "rejected": self.rejected,
            "duplicates": self.duplicates,
            "skipped": self.skipped,
            "errors": self.errors,
            "claims": self.claims,
        }


DispatchFn = Callable[[str, Mapping[str, object], int], None]
RecognizeFallback = Callable[[IssueEnvelope], RecognizedRequest | None]
ClaimReview = Callable[..., ClaimPlan]


class IntakeService:
    """Run one idempotent scan over GitCode Issues."""

    def __init__(
        self,
        *,
        client: object,
        store: ClaimStore,
        target_repo: str,
        registry: RegistrySnapshot | None = None,
        approval_config: ApprovalConfig | None = None,
        route_policy: RoutePolicy | None = None,
        dispatch_workflow: DispatchFn,
        recognize_fallback: RecognizeFallback | None = None,
        claim_agent: ClaimReview | None = None,
        clock: Callable[[], datetime] = _utc_now,
        lease_ttl_minutes: int = 15,
    ):
        self.client = client
        self.store = store
        self.target_repo = target_repo
        self.registry = registry or RegistrySnapshot.load()
        self.approval_config = approval_config or ApprovalConfig.load()
        self.route_policy = route_policy or RoutePolicy(target_repo=target_repo)
        self.dispatch_workflow = dispatch_workflow
        self.recognize_fallback = recognize_fallback
        self.claim_agent = claim_agent
        self.clock = clock
        self.lease_ttl = timedelta(minutes=lease_ttl_minutes)

    # ── GitCode read/write helpers ───────────────────────────────────────
    def _list_comments(self, issue_number: int) -> list[IssueComment]:
        lister = getattr(self.client, "list_issue_comments", None)
        if not callable(lister):
            return []
        try:
            raw = lister(target_repo=self.target_repo, number=issue_number)
        except Exception as error:
            # Fail closed: never treat a comment read failure as "unclaimed".
            raise IntakeScanError(
                f"failed to list comments for issue #{issue_number}: {error}"
            ) from error
        if not isinstance(raw, list):
            raise IntakeScanError(
                f"issue #{issue_number} comment list is not an array"
            )
        return [
            comment
            if isinstance(comment, IssueComment)
            else IssueComment.from_mapping(comment)
            for comment in raw
            if isinstance(comment, (IssueComment, Mapping))
        ]

    def _get_issue(self, issue_number: int) -> Mapping[str, object] | None:
        getter = getattr(self.client, "get_issue", None)
        if not callable(getter):
            return None
        try:
            issue = getter(target_repo=self.target_repo, number=issue_number)
        except Exception as error:
            raise IntakeScanError(
                f"failed to read issue #{issue_number}: {error}"
            ) from error
        return issue if isinstance(issue, Mapping) else None

    def _list_open_issues(self) -> list[Mapping[str, object]]:
        lister = getattr(self.client, "list_issues", None)
        if not callable(lister):
            raise IntakeScanError("GitCode client cannot list issues")
        try:
            issues = lister(target_repo=self.target_repo, state="open")
        except Exception as error:
            raise IntakeScanError(f"failed to list open issues: {error}") from error
        if not isinstance(issues, list):
            raise IntakeScanError("issue list is not an array")
        return [issue for issue in issues if isinstance(issue, Mapping)]

    def _create_comment(self, issue_number: int, body: str) -> None:
        commenter = getattr(self.client, "create_issue_comment", None)
        if not callable(commenter):
            raise IntakeScanError("GitCode client cannot create comments")
        try:
            commenter(
                target_repo=self.target_repo,
                number=issue_number,
                body=body,
            )
        except Exception as error:
            raise IntakeScanError(
                f"failed to comment on issue #{issue_number}: {error}"
            ) from error

    def _linked_open_pr(self, issue_number: int) -> str:
        lookup = getattr(self.client, "list_issue_pull_requests", None)
        if not callable(lookup):
            return ""
        try:
            pulls = lookup(
                target_repo=self.target_repo, number=issue_number
            )
        except Exception as error:
            raise IntakeScanError(
                f"failed to list linked PRs for issue #{issue_number}: {error}"
            ) from error
        if not isinstance(pulls, list):
            return ""
        for pull in pulls:
            if not isinstance(pull, Mapping):
                continue
            if str(pull.get("state", "")).lower() in {"open", "opened"}:
                return str(pull.get("url", "") or "")
        return ""

    # ── Claim record helpers ─────────────────────────────────────────────
    def _new_record(
        self,
        *,
        issue_number: int,
        dedupe_key: str,
        state: str,
        now: str,
        scenario: str = "",
        executor_workflow: str = "",
        dispatch_inputs: Mapping[str, object] | None = None,
        recognized: RecognizedRequest | None = None,
        request_id: str = "",
        approved_by: str = "",
        approval_comment_id: int | None = None,
    ) -> ClaimRecord:
        return ClaimRecord(
            claim_id=claim_id_for(issue_number, dedupe_key),
            issue_number=issue_number,
            dedupe_key=dedupe_key,
            state=state,
            scenario=scenario,
            executor_workflow=executor_workflow,
            dispatch_inputs=dict(dispatch_inputs or {}),
            recognized=recognized.to_dict() if recognized else {},
            request_id=request_id,
            approved_by=approved_by,
            approval_comment_id=approval_comment_id,
            created_at=now,
            updated_at=now,
            history=({"state": state, "at": now},),
        )

    def _update(
        self,
        stored: StoredClaim,
        state: str,
        *,
        now: str,
        reason: str = "",
        **updates: object,
    ) -> StoredClaim:
        updated = stored.record.with_state(
            state, now=now, reason=reason, **updates
        )
        return self.store.update(updated, stored.sha)

    def _ensure_store(self) -> None:
        try:
            self.store.ensure_ready()
        except Exception as error:
            raise IntakeScanError(f"ClaimStore is unavailable: {error}") from error

    def _load_claims(self) -> list[StoredClaim]:
        try:
            return self.store.list_all()
        except Exception as error:
            raise IntakeScanError(f"failed to read ClaimStore: {error}") from error

    # ── Recognition / routing ────────────────────────────────────────────
    def _recognize(
        self, envelope: IssueEnvelope
    ) -> RecognizedRequest | None:
        try:
            return try_fast_parse(envelope, registry=self.registry)
        except FastParseError:
            raise
        except Exception:
            # Unexpected parser bugs should not be disguised as natural language.
            raise
        # pragma: no cover - unreachable, kept for clarity
        return None

    def _recognize_or_fallback(
        self, envelope: IssueEnvelope
    ) -> RecognizedRequest | None:
        try:
            parsed = try_fast_parse(envelope, registry=self.registry)
        except FastParseError:
            raise
        if parsed is not None:
            return parsed
        if self.recognize_fallback is not None:
            return self.recognize_fallback(envelope)
        return None

    def _refresh_pending_comment(
        self,
        stored: StoredClaim,
        comments: Sequence[IssueComment],
    ) -> None:
        record = stored.record
        if not record.recognized or not record.scenario or not record.executor_workflow:
            return
        try:
            recognized = RecognizedRequest.from_mapping(record.recognized)
        except IntakeContractError:
            return
        decision = RouteDecision(
            scenario=record.scenario,
            executor_workflow=record.executor_workflow,
            dispatch_inputs=dict(record.dispatch_inputs),
            dedupe_key=record.dedupe_key,
            reason="",
        )
        expected = render_pending_approval_comment(
            recognized=recognized,
            decision=decision,
            request_id=record.request_id,
        )
        marker = (
            f"<!-- oe-autopilot:request:{record.request_id} -->"
            if record.request_id
            else ""
        )
        matching = [
            comment
            for comment in comments
            if PENDING_APPROVAL_MARKER in comment.body
            and (not marker or marker in comment.body)
        ]
        if not matching:
            return
        latest = max(matching, key=lambda comment: comment.id)
        if latest.body.strip() == expected.strip():
            return
        updater = getattr(self.client, "update_issue_comment", None)
        if callable(updater) and latest.id > 0:
            try:
                updater(
                    target_repo=self.target_repo,
                    comment_id=latest.id,
                    body=expected,
                )
                return
            except Exception:
                pass
        # Fallback: post a fresh pending comment. The newer comment id is
        # picked up as `latest` on the next scan, so no repeat spam occurs.
        self._create_comment(record.issue_number, expected)

    # ── Approval handling ────────────────────────────────────────────────
    def _handle_pending_approval(
        self,
        stored: StoredClaim,
        envelope: IssueEnvelope,
        comments: Sequence[IssueComment],
        *,
        now: str,
        summary: ScanSummary,
        can_dispatch: bool,
    ) -> StoredClaim:
        record = stored.record
        decision = find_approval_decision(
            comments,
            request_id=record.request_id,
            config=self.approval_config,
            issue_author=envelope.author,
        )
        if decision is None:
            self._refresh_pending_comment(stored, comments)
            summary.skipped.append(
                {
                    "issue_number": record.issue_number,
                    "reason": "awaiting approval",
                    "request_id": record.request_id,
                }
            )
            return stored
        if decision.action == "reject":
            updated = self._update(
                stored,
                "rejected",
                now=now,
                reason=f"rejected by {decision.author}: {decision.reason}".strip(),
                approved_by=decision.author,
                approval_comment_id=decision.comment_id,
            )
            self._create_comment(
                record.issue_number,
                render_rejected_comment(
                    f"维护者 {decision.author} 拒绝了该请求"
                    + (f"：{decision.reason}" if decision.reason else "。")
                ),
            )
            summary.rejected.append(
                {
                    "issue_number": record.issue_number,
                    "reason": decision.reason or "rejected by approver",
                    "by": decision.author,
                }
            )
            return updated
        if decision.action == "recheck":
            updated = self._update(
                stored,
                "need-info",
                now=now,
                reason=f"recheck requested by {decision.author}",
                request_id="",
            )
            summary.need_info.append(
                {
                    "issue_number": record.issue_number,
                    "reason": "recheck requested by approver",
                }
            )
            return updated
        # approve
        updated = self._update(
            stored,
            "approved",
            now=now,
            reason=f"approved by {decision.author}",
            approved_by=decision.author,
            approval_comment_id=decision.comment_id,
        )
        if can_dispatch:
            updated = self._dispatch_approved(updated, summary, now=now)
        return updated

    # ── Dispatch handling ────────────────────────────────────────────────
    def _dispatch_approved(
        self,
        stored: StoredClaim,
        summary: ScanSummary,
        *,
        now: str,
    ) -> StoredClaim:
        record = stored.record
        try:
            open_pr = self._linked_open_pr(record.issue_number)
        except IntakeScanError as error:
            summary.errors.append(
                {
                    "issue_number": record.issue_number,
                    "stage": "linked_pr_check",
                    "error": str(error),
                }
            )
            return stored
        if open_pr:
            updated = self._update(
                stored,
                "duplicate",
                now=now,
                reason=f"open PR already linked: {open_pr}",
                workflow_run_url=open_pr,
            )
            self._create_comment(
                record.issue_number,
                render_duplicate_comment(record.issue_number, record.dedupe_key),
            )
            summary.duplicates.append(
                {
                    "issue_number": record.issue_number,
                    "reason": "linked PR exists",
                    "pr_url": open_pr,
                }
            )
            return updated

        owner = f"scan-{now}"
        try:
            leased = self._update(
                stored,
                "claimed",
                now=now,
                reason="claim lease acquired",
                lease_owner=owner,
                lease_expires_at=_iso(
                    datetime.fromisoformat(now.replace("Z", "+00:00"))
                    + self.lease_ttl
                ),
            )
        except ClaimConflictError:
            summary.skipped.append(
                {
                    "issue_number": record.issue_number,
                    "reason": "claim lease conflict",
                }
            )
            return stored
        except ClaimStoreError as error:
            summary.errors.append(
                {
                    "issue_number": record.issue_number,
                    "stage": "lease",
                    "error": str(error),
                }
            )
            return stored

        manual_only = record.scenario == "oe-upgrade"
        if not manual_only:
            try:
                self.dispatch_workflow(
                    leased.record.executor_workflow,
                    dict(leased.record.dispatch_inputs),
                    leased.record.issue_number,
                )
            except Exception as error:
                # Keep state approved so a later scan retries. No accepted comment
                # is posted for a dispatch that did not succeed.
                try:
                    rolled_back = self._update(
                        leased,
                        "approved",
                        now=now,
                        reason=f"dispatch failed: {error}",
                        lease_owner="",
                        lease_expires_at="",
                    )
                except ClaimStoreError:
                    rolled_back = leased
                summary.errors.append(
                    {
                        "issue_number": record.issue_number,
                        "stage": "dispatch",
                        "error": str(error),
                    }
                )
                return rolled_back

            dispatched = self._update(
                leased,
                "dispatched",
                now=now,
                reason="workflow dispatched",
                lease_owner="",
                lease_expires_at="",
            )
        else:
            dispatched = self._update(
                leased,
                "claimed",
                now=now,
                reason="claimed; manual dispatch required",
                lease_owner="",
                lease_expires_at="",
            )
        try:
            self._create_comment(
                record.issue_number,
                render_accepted_comment(record.scenario),
            )
        except IntakeScanError as error:
            summary.errors.append(
                {
                    "issue_number": record.issue_number,
                    "stage": "accepted_comment",
                    "error": str(error),
                }
            )
        summary.dispatched.append(
            {
                "issue_number": record.issue_number,
                "claim_id": record.claim_id,
                "scenario": record.scenario,
                "workflow": "" if manual_only else record.executor_workflow,
                "manual": manual_only,
            }
        )
        return dispatched

    # ── New/re-recognized requests ───────────────────────────────────────
    def _has_legacy_marker(self, comments: Sequence[IssueComment]) -> bool:
        for comment in comments:
            if any(marker in comment.body for marker in LEGACY_COMMENT_MARKERS):
                return True
            if any(text in comment.body for text in LEGACY_COMMENT_TEXT):
                return True
        return False

    def _handle_recognized(
        self,
        *,
        envelope: IssueEnvelope,
        comments: Sequence[IssueComment],
        recognized: RecognizedRequest,
        existing: StoredClaim | None,
        now: str,
        summary: ScanSummary,
        active_claims: list[StoredClaim],
        can_dispatch: bool,
    ) -> StoredClaim | None:
        issue_number = envelope.number
        try:
            decision: RouteDecision = route_request(
                recognized,
                issue_number=issue_number,
                registry=self.registry,
                policy=self.route_policy,
            )
        except RouteError as error:
            reason = str(error)
            return self._record_need_info_or_reject(
                envelope=envelope,
                comments=comments,
                recognized=recognized,
                existing=existing,
                reason=reason,
                now=now,
                summary=summary,
            )

        if decision.scenario == "reject":
            return self._record_need_info_or_reject(
                envelope=envelope,
                comments=comments,
                recognized=recognized,
                existing=existing,
                reason=decision.reason,
                now=now,
                summary=summary,
            )

        claim_plan: ClaimPlan | None = None
        if self.claim_agent is not None:
            try:
                candidate = self.claim_agent(
                    envelope=envelope,
                    recognized=recognized,
                    decision=decision,
                    active_claims=active_claims,
                    comments=comments,
                )
            except Exception as error:
                summary.errors.append(
                    {
                        "issue_number": issue_number,
                        "stage": "claim_agent",
                        "error": str(error),
                    }
                )
            else:
                if isinstance(candidate, ClaimPlan):
                    claim_plan = candidate

        if (
            claim_plan is not None
            and claim_plan.action == "duplicate"
            and claim_plan.linked_issue
        ):
            linked = next(
                (
                    other
                    for other in active_claims
                    if other.record.issue_number == claim_plan.linked_issue
                    and other.record.issue_number != issue_number
                ),
                None,
            )
            if linked is not None:
                return self._record_duplicate(
                    envelope=envelope,
                    comments=comments,
                    recognized=recognized,
                    existing=existing,
                    linked_issue=linked.record.issue_number,
                    decision=decision,
                    now=now,
                    summary=summary,
                )

        for other in active_claims:
            if (
                other.record.issue_number != issue_number
                and other.record.dedupe_key == decision.dedupe_key
            ):
                return self._record_duplicate(
                    envelope=envelope,
                    comments=comments,
                    recognized=recognized,
                    existing=existing,
                    linked_issue=other.record.issue_number,
                    decision=decision,
                    now=now,
                    summary=summary,
                )

        request_id = request_id_for(recognized)
        whitelisted = self.approval_config.is_whitelisted(
            envelope.author, author_role=envelope.author_role
        )
        state = "approved" if whitelisted else "pending_approval"
        approved_by = envelope.author if whitelisted else ""

        record = self._new_record(
            issue_number=issue_number,
            dedupe_key=decision.dedupe_key,
            state=state,
            now=now,
            scenario=decision.scenario,
            executor_workflow=decision.executor_workflow,
            dispatch_inputs=decision.dispatch_inputs,
            recognized=recognized,
            request_id=request_id,
            approved_by=approved_by,
        )
        if existing is not None:
            # need-info issue edited into a valid request: update in place.
            base = existing.record.with_state(
                state,
                now=now,
                reason="re-recognized after edit",
                dedupe_key=decision.dedupe_key,
                scenario=decision.scenario,
                executor_workflow=decision.executor_workflow,
                dispatch_inputs=dict(decision.dispatch_inputs),
                recognized=recognized.to_dict(),
                request_id=request_id,
                approved_by=approved_by,
                approval_comment_id=None,
            )
            stored = self.store.update(base, existing.sha)
        else:
            try:
                stored = self.store.create(record)
            except ClaimAlreadyExistsError:
                summary.skipped.append(
                    {
                        "issue_number": issue_number,
                        "reason": "claim already exists",
                    }
                )
                return None
        self._remember(summary, stored)
        if stored.record.state in ACTIVE_CLAIM_STATES:
            active_claims.append(stored)

        if state == "pending_approval":
            if not _comment_contains_request(
                comments, request_id, PENDING_APPROVAL_MARKER
            ):
                self._create_comment(
                    issue_number,
                    render_pending_approval_comment(
                        recognized=recognized,
                        decision=decision,
                        request_id=request_id,
                    ),
                )
            summary.pending_approval.append(
                {
                    "issue_number": issue_number,
                    "request_id": request_id,
                    "scenario": decision.scenario,
                }
            )
            return stored

        if can_dispatch:
            stored = self._dispatch_approved(stored, summary, now=now)
        else:
            summary.skipped.append(
                {
                    "issue_number": issue_number,
                    "reason": "dispatch limit reached",
                }
            )
        return stored

    def _remember(self, summary: ScanSummary, stored: StoredClaim) -> None:
        summary.claims.append(
            {
                "issue_number": stored.record.issue_number,
                "claim_id": stored.record.claim_id,
                "state": stored.record.state,
                "request_id": stored.record.request_id,
            }
        )

    def _record_need_info_or_reject(
        self,
        *,
        envelope: IssueEnvelope,
        comments: Sequence[IssueComment],
        recognized: RecognizedRequest,
        existing: StoredClaim | None,
        reason: str,
        now: str,
        summary: ScanSummary,
    ) -> StoredClaim | None:
        request_id = request_id_for(recognized)
        if recognized.needs_input:
            state = "need-info"
            key = claim_id_for(
                envelope.number,
                f"need-info:{request_id}",
            )
            dedupe_key = f"need-info:{self.target_repo.lower()}:{envelope.number}:{request_id}"
        else:
            state = "rejected"
            key = claim_id_for(
                envelope.number,
                f"rejected:{self.target_repo.lower()}:{envelope.number}:{hashlib.sha256(envelope.body.encode('utf-8')).hexdigest()[:12]}",
            )
            dedupe_key = f"rejected:{self.target_repo.lower()}:{envelope.number}"
        if existing is not None:
            updated = existing.record.with_state(
                state,
                now=now,
                reason=reason,
                dedupe_key=dedupe_key,
                recognized=recognized.to_dict(),
                request_id=request_id,
                scenario="reject",
                executor_workflow="none",
                dispatch_inputs={},
            )
            stored = self.store.update(updated, existing.sha)
        else:
            record = ClaimRecord(
                claim_id=key,
                issue_number=envelope.number,
                dedupe_key=dedupe_key,
                state=state,
                scenario="reject",
                executor_workflow="none",
                recognized=recognized.to_dict(),
                request_id=request_id,
                created_at=now,
                updated_at=now,
                history=({"state": state, "at": now, "reason": reason},),
            )
            try:
                stored = self.store.create(record)
            except ClaimAlreadyExistsError:
                return None
        self._remember(summary, stored)
        marker = NEED_INFO_MARKER if state == "need-info" else REJECTED_COMMENT_MARKER
        if not _comment_contains_request(comments, request_id, marker):
            if state == "need-info":
                body = render_need_info_comment(
                    recognized=recognized,
                    reason=reason,
                    request_id=request_id,
                )
                summary.need_info.append(
                    {
                        "issue_number": envelope.number,
                        "reason": reason,
                        "request_id": request_id,
                    }
                )
            else:
                body = render_rejected_comment(reason)
                summary.rejected.append(
                    {
                        "issue_number": envelope.number,
                        "reason": reason,
                    }
                )
            self._create_comment(envelope.number, body)
        return stored

    def _record_duplicate(
        self,
        *,
        envelope: IssueEnvelope,
        comments: Sequence[IssueComment],
        recognized: RecognizedRequest,
        existing: StoredClaim | None,
        linked_issue: int,
        decision: RouteDecision,
        now: str,
        summary: ScanSummary,
    ) -> StoredClaim | None:
        request_id = request_id_for(recognized)
        dedupe_key = f"duplicate:{decision.dedupe_key}:issue-{envelope.number}"
        if existing is not None:
            updated = existing.record.with_state(
                "duplicate",
                now=now,
                reason=f"duplicate of issue #{linked_issue}",
                dedupe_key=dedupe_key,
                scenario=decision.scenario,
                executor_workflow=decision.executor_workflow,
                dispatch_inputs=dict(decision.dispatch_inputs),
                recognized=recognized.to_dict(),
                request_id=request_id,
            )
            stored = self.store.update(updated, existing.sha)
        else:
            record = ClaimRecord(
                claim_id=claim_id_for(envelope.number, dedupe_key),
                issue_number=envelope.number,
                dedupe_key=dedupe_key,
                state="duplicate",
                scenario=decision.scenario,
                executor_workflow=decision.executor_workflow,
                dispatch_inputs=dict(decision.dispatch_inputs),
                recognized=recognized.to_dict(),
                request_id=request_id,
                created_at=now,
                updated_at=now,
                history=(
                    {
                        "state": "duplicate",
                        "at": now,
                        "reason": f"duplicate of issue #{linked_issue}",
                    },
                ),
            )
            try:
                stored = self.store.create(record)
            except ClaimAlreadyExistsError:
                return None
        self._remember(summary, stored)
        if not _comment_contains_request(comments, request_id, REJECTED_COMMENT_MARKER):
            self._create_comment(
                envelope.number,
                render_duplicate_comment(linked_issue, decision.dedupe_key),
            )
        summary.duplicates.append(
            {
                "issue_number": envelope.number,
                "linked_issue": linked_issue,
                "dedupe_key": decision.dedupe_key,
            }
        )
        return stored

    # ── Main scan ────────────────────────────────────────────────────────
    def run(
        self,
        *,
        issue_number: int | None = None,
        max_issues: int = 1,
    ) -> dict[str, object]:
        if issue_number is not None and issue_number <= 0:
            raise IntakeScanError("issue_number must be positive")
        if issue_number is None and max_issues < 1:
            raise IntakeScanError("max_issues must be a positive integer")

        claims = self._load_claims()
        claims_by_issue: dict[int, list[StoredClaim]] = {}
        for stored in claims:
            claims_by_issue.setdefault(stored.record.issue_number, []).append(
                stored
            )

        if issue_number is not None:
            issue = self._get_issue(issue_number)
            if issue is None:
                return ScanSummary().to_dict()
            issues = [issue]
        else:
            issues = self._list_open_issues()

        issues_by_number: dict[int, Mapping[str, object]] = {}
        for issue in issues:
            try:
                number = int(issue.get("number", issue.get("iid", 0)))
            except (TypeError, ValueError):
                continue
            if number > 0:
                issues_by_number[number] = issue

        # Stable ordering: oldest/highest priority by issue number ascending.
        summary = ScanSummary()
        limit = 1 if issue_number is not None else max_issues
        dispatched_count = 0

        for number in sorted(issues_by_number):
            summary.processed += 1
            if dispatched_count >= limit:
                summary.skipped.append(
                    {"issue_number": number, "reason": "dispatch limit reached"}
                )
                continue
            issue = issues_by_number[number]
            envelope = IssueEnvelope.from_issue(issue, repo=self.target_repo)
            if envelope.state not in {"open", "opened"}:
                summary.skipped.append(
                    {"issue_number": number, "reason": "issue is not open"}
                )
                continue
            issue_claims = claims_by_issue.get(number, [])
            body_hash = _issue_body_hash(envelope)
            terminal = None
            stale_ignored = None
            for stored in issue_claims:
                record = stored.record
                if record.state == "ignored":
                    if record.dedupe_key.endswith(f":{body_hash}"):
                        terminal = stored
                        break
                    stale_ignored = stored
                    continue
                if record.state in TERMINAL_CLAIM_STATES:
                    terminal = stored
                    break
            if terminal is not None:
                summary.skipped.append(
                    {
                        "issue_number": number,
                        "reason": f"claim is {terminal.record.state}",
                    }
                )
                continue

            pending = next(
                (
                    stored
                    for stored in issue_claims
                    if stored.record.state == "pending_approval"
                ),
                None,
            )
            approved = next(
                (
                    stored
                    for stored in issue_claims
                    if stored.record.state == "approved"
                ),
                None,
            )
            need_info = next(
                (
                    stored
                    for stored in issue_claims
                    if stored.record.state == "need-info"
                ),
                None,
            )

            now = _iso(self.clock())
            try:
                if pending is not None:
                    self._handle_pending_approval(
                        pending,
                        envelope,
                        self._list_comments(number),
                        now=now,
                        summary=summary,
                        can_dispatch=dispatched_count < limit,
                    )
                    # If approval just dispatched, count via summary diff.
                    if summary.dispatched and any(
                        item.get("issue_number") == number
                        for item in summary.dispatched
                    ):
                        dispatched_count = len(summary.dispatched)
                    continue
                if approved is not None:
                    before = len(summary.dispatched)
                    self._dispatch_approved(approved, summary, now=now)
                    if len(summary.dispatched) > before:
                        dispatched_count += 1
                    continue

                # No active claim yet: inspect markers/approval context.
                comments = self._list_comments(number)
                reuse = need_info if need_info is not None else stale_ignored
                if reuse is not None:
                    parsed = self._recognize_or_fallback(envelope)
                    if parsed is None:
                        if reuse.record.state == "ignored":
                            self._record_ignored(
                                envelope=envelope,
                                existing=reuse,
                                now=now,
                                summary=summary,
                            )
                        else:
                            summary.skipped.append(
                                {
                                    "issue_number": number,
                                    "reason": "still need info",
                                }
                            )
                        continue
                    new_request_id = request_id_for(parsed)
                    if (
                        reuse.record.state == "need-info"
                        and new_request_id == reuse.record.request_id
                    ):
                        summary.skipped.append(
                            {
                                "issue_number": number,
                                "reason": "need-info unchanged",
                            }
                        )
                        continue
                    before = len(summary.dispatched)
                    self._handle_recognized(
                        envelope=envelope,
                        comments=comments,
                        recognized=parsed,
                        existing=reuse,
                        now=now,
                        summary=summary,
                        active_claims=claims,
                        can_dispatch=dispatched_count < limit,
                    )
                    if len(summary.dispatched) > before:
                        dispatched_count += 1
                    continue

                if self._has_legacy_marker(comments):
                    summary.skipped.append(
                        {
                            "issue_number": number,
                            "reason": "legacy comment marker present",
                        }
                    )
                    continue

                try:
                    parsed = self._recognize_or_fallback(envelope)
                except FastParseError as error:
                    rejected = self._record_rejected_parse_error(
                        envelope=envelope,
                        comments=comments,
                        reason=str(error),
                        now=now,
                        summary=summary,
                    )
                    if rejected is not None:
                        self._remember(summary, rejected)
                    continue
                if parsed is None:
                    if self.recognize_fallback is not None:
                        self._record_ignored(
                            envelope=envelope,
                            existing=None,
                            now=now,
                            summary=summary,
                        )
                    else:
                        summary.skipped.append(
                            {
                                "issue_number": number,
                                "reason": "not recognized as an image request",
                            }
                        )
                    continue
                before = len(summary.dispatched)
                self._handle_recognized(
                    envelope=envelope,
                    comments=comments,
                    recognized=parsed,
                    existing=None,
                    now=now,
                    summary=summary,
                    active_claims=claims,
                    can_dispatch=dispatched_count < limit,
                )
                if len(summary.dispatched) > before:
                    dispatched_count += 1
            except ClaimConflictError as error:
                summary.errors.append(
                    {
                        "issue_number": number,
                        "stage": "claim",
                        "error": str(error),
                    }
                )
            except (ClaimStoreError, IntakeScanError, IntakeContractError) as error:
                summary.errors.append(
                    {
                        "issue_number": number,
                        "stage": "scan",
                        "error": str(error),
                    }
                )
        return summary.to_dict()

    def _record_ignored(
        self,
        *,
        envelope: IssueEnvelope,
        existing: StoredClaim | None,
        now: str,
        summary: ScanSummary,
    ) -> StoredClaim | None:
        body_hash = _issue_body_hash(envelope)
        dedupe_key = (
            f"ignored:{self.target_repo.lower()}:{envelope.number}:{body_hash}"
        )
        if existing is not None:
            updated = existing.record.with_state(
                "ignored",
                now=now,
                reason="not recognized as an image request",
                dedupe_key=dedupe_key,
                scenario="",
                executor_workflow="",
                dispatch_inputs={},
                recognized={},
                request_id="",
            )
            stored = self.store.update(updated, existing.sha)
            self._remember(summary, stored)
            summary.skipped.append(
                {
                    "issue_number": envelope.number,
                    "reason": "not recognized as an image request",
                }
            )
            return stored
        record = ClaimRecord(
            claim_id=claim_id_for(envelope.number, dedupe_key),
            issue_number=envelope.number,
            dedupe_key=dedupe_key,
            state="ignored",
            created_at=now,
            updated_at=now,
            history=(
                {
                    "state": "ignored",
                    "at": now,
                    "reason": "not recognized as an image request",
                },
            ),
        )
        try:
            stored = self.store.create(record)
        except ClaimAlreadyExistsError:
            return None
        self._remember(summary, stored)
        summary.skipped.append(
            {
                "issue_number": envelope.number,
                "reason": "not recognized as an image request",
            }
        )
        return stored

    def _record_rejected_parse_error(
        self,
        *,
        envelope: IssueEnvelope,
        comments: Sequence[IssueComment],
        reason: str,
        now: str,
        summary: ScanSummary,
    ) -> StoredClaim | None:
        body_hash = hashlib.sha256(
            (envelope.title + "\n" + envelope.body).encode("utf-8")
        ).hexdigest()[:12]
        dedupe_key = f"rejected:{self.target_repo.lower()}:{envelope.number}:{body_hash}"
        record = ClaimRecord(
            claim_id=claim_id_for(envelope.number, dedupe_key),
            issue_number=envelope.number,
            dedupe_key=dedupe_key,
            state="rejected",
            scenario="reject",
            executor_workflow="none",
            created_at=now,
            updated_at=now,
            history=(
                {"state": "rejected", "at": now, "reason": reason},
            ),
        )
        try:
            stored = self.store.create(record)
        except ClaimAlreadyExistsError:
            return None
        if not any(REJECTED_COMMENT_MARKER in c.body for c in comments):
            self._create_comment(
                envelope.number, render_rejected_comment(reason)
            )
        summary.rejected.append(
            {"issue_number": envelope.number, "reason": reason}
        )
        return stored


def _issue_body_hash(envelope: IssueEnvelope) -> str:
    return hashlib.sha256(
        (envelope.title + "\n" + envelope.body).encode("utf-8")
    ).hexdigest()[:12]


def _comment_contains_request(
    comments: Iterable[IssueComment], request_id: str, marker: str
) -> bool:
    for comment in comments:
        if marker in comment.body and (
            not request_id
            or f"<!-- oe-autopilot:request:{request_id} -->" in comment.body
        ):
            return True
    return False
