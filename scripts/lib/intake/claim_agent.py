"""Claim Agent: read-only semantic review before deterministic ClaimPolicy."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Iterable, Mapping, Sequence

from scripts.lib.intake.ai_client import IntakeAgentError
from scripts.lib.intake.models import (
    ClaimPlan,
    IntakeContractError,
    IssueComment,
    IssueEnvelope,
    RecognizedRequest,
    RouteDecision,
)
from scripts.lib.intake.claim_store import StoredClaim

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PROMPT_PATH = PROJECT_ROOT / ".github" / "agents" / "issue-claim.md"


def _prompt_text(path: Path | None = None) -> str:
    prompt_path = path or PROMPT_PATH
    try:
        return prompt_path.read_text(encoding="utf-8")
    except OSError as error:
        raise IntakeAgentError(
            f"claim Agent prompt is unavailable: {prompt_path}: {error}"
        ) from error


class ClaimAgent:
    """Advisory semantic duplicate/review Agent; never owns writes or state."""

    def __init__(
        self,
        ai_client: object,
        *,
        prompt_path: Path | None = None,
    ):
        self.ai_client = ai_client
        self.system_prompt = _prompt_text(prompt_path)

    def review(
        self,
        *,
        envelope: IssueEnvelope,
        recognized: RecognizedRequest,
        decision: RouteDecision,
        active_claims: Sequence[StoredClaim] = (),
        comments: Sequence[IssueComment] = (),
    ) -> ClaimPlan:
        context = {
            "issue": {
                "number": envelope.number,
                "title": envelope.title,
                "body": envelope.body[:8000],
                "author": envelope.author,
            },
            "recognized": recognized.to_dict(),
            "route_decision": decision.to_dict(),
            "active_claims": [
                {
                    "issue_number": stored.record.issue_number,
                    "dedupe_key": stored.record.dedupe_key,
                    "scenario": stored.record.scenario,
                    "state": stored.record.state,
                    "request_id": stored.record.request_id,
                }
                for stored in active_claims
                if stored.record.issue_number != envelope.number
            ],
            "recent_comments": [
                {"author": comment.author, "body": comment.body[:1000]}
                for comment in list(comments)[-5:]
            ],
        }
        user_prompt = (
            "Review the structured intake request and return one JSON object "
            "matching the required ClaimPlan shape.\n\n"
            "CONTEXT_JSON:\n"
            + json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        )
        raw = self.ai_client.complete_json(
            system_prompt=self.system_prompt,
            user_prompt=user_prompt,
        )
        if not isinstance(raw, Mapping):
            raise IntakeAgentError("claim Agent must return a JSON object")
        payload = dict(raw)
        try:
            plan = ClaimPlan.from_mapping(payload)
        except IntakeContractError as error:
            raise IntakeAgentError(
                f"claim Agent returned invalid schema: {error}"
            ) from error
        # The deterministic route owns the canonical dedupe key.
        return replace(plan, dedupe_key=decision.dedupe_key)
