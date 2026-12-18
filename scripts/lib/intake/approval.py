"""Whitelist, approver and Issue comment command policy."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Mapping

import yaml

from scripts.lib.intake.models import IntakeContractError, IssueComment


PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_WHITELIST_FILE = PROJECT_ROOT / "config" / "intake-whitelist.yml"
DEFAULT_APPROVERS_FILE = PROJECT_ROOT / "config" / "intake-approvers.yml"

_TRUSTED_ROLES = frozenset({"maintainer", "owner", "admin"})
_COMMAND_RE = re.compile(
    r"^\s*/autopilot\s+(?P<action>approve|reject|recheck)"
    r"(?:\s+(?P<request_id>req-[0-9a-fA-F]+))?"
    r"(?:\s+(?P<reason>.*?))?\s*$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ApprovalCommand:
    action: str
    request_id: str
    reason: str
    comment_id: int
    author: str
    author_role: str
    created_at: str


@dataclass(frozen=True)
class ApprovalConfig:
    whitelist: frozenset[str] = field(default_factory=frozenset)
    approvers: frozenset[str] = field(default_factory=frozenset)
    whitelist_file: Path = DEFAULT_WHITELIST_FILE
    approvers_file: Path = DEFAULT_APPROVERS_FILE

    @classmethod
    def load(
        cls,
        *,
        whitelist_file: Path | str | None = None,
        approvers_file: Path | str | None = None,
    ) -> "ApprovalConfig":
        return cls(
            whitelist=frozenset(
                _load_usernames(
                    Path(whitelist_file or DEFAULT_WHITELIST_FILE),
                    key="whitelist",
                )
            ),
            approvers=frozenset(
                _load_usernames(
                    Path(approvers_file or DEFAULT_APPROVERS_FILE),
                    key="approvers",
                )
            ),
            whitelist_file=Path(whitelist_file or DEFAULT_WHITELIST_FILE),
            approvers_file=Path(approvers_file or DEFAULT_APPROVERS_FILE),
        )

    @staticmethod
    def _normalize_username(value: object) -> str:
        return str(value or "").strip().lstrip("@").lower()

    def is_whitelisted(
        self,
        author: object,
        *,
        author_role: object = "",
    ) -> bool:
        name = self._normalize_username(author)
        role = str(author_role or "").strip().lower()
        if role in _TRUSTED_ROLES:
            return True
        return bool(name) and name in self.whitelist

    def is_approver(
        self,
        author: object,
        *,
        author_role: object = "",
    ) -> bool:
        name = self._normalize_username(author)
        role = str(author_role or "").strip().lower()
        if role in _TRUSTED_ROLES:
            return True
        return bool(name) and name in self.approvers


def _load_usernames(path: Path, *, key: str) -> set[str]:
    if not path.is_file():
        return set()
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as error:
        raise IntakeContractError(f"invalid approval config {path}: {error}") from error
    if not isinstance(raw, Mapping):
        raise IntakeContractError(f"{path}: expected a mapping")
    values = raw.get(key) or []
    if not isinstance(values, list):
        raise IntakeContractError(f"{path}: {key} must be an array")
    return {
        str(value).strip().lstrip("@").lower()
        for value in values
        if str(value).strip()
    }


def parse_approval_commands(
    comments: Iterable[IssueComment | Mapping[str, object]],
) -> list[ApprovalCommand]:
    """Parse /autopilot commands from Issue comments in chronological order."""

    parsed: list[IssueComment] = []
    for comment in comments:
        if isinstance(comment, IssueComment):
            parsed.append(comment)
        elif isinstance(comment, Mapping):
            parsed.append(IssueComment.from_mapping(comment))
    commands: list[ApprovalCommand] = []
    for comment in parsed:
        for line in comment.body.splitlines():
            match = _COMMAND_RE.match(line)
            if match is None:
                continue
            commands.append(
                ApprovalCommand(
                    action=match.group("action").lower(),
                    request_id=(match.group("request_id") or "").strip(),
                    reason=(match.group("reason") or "").strip(),
                    comment_id=comment.id,
                    author=comment.author,
                    author_role=comment.author_role,
                    created_at=comment.created_at,
                )
            )
    return commands


def find_approval_decision(
    comments: Iterable[IssueComment | Mapping[str, object]],
    *,
    request_id: str,
    config: ApprovalConfig,
    issue_author: str = "",
) -> ApprovalCommand | None:
    """Return the first valid approver decision for one request id.

    Commands from non-approvers, stale request ids, or the issue author trying
    to approve their own request are ignored.
    """

    expected = request_id.strip()
    if not expected:
        return None
    for command in parse_approval_commands(comments):
        if command.request_id != expected:
            continue
        if not config.is_approver(
            command.author, author_role=command.author_role
        ):
            continue
        if (
            command.action == "approve"
            and issue_author
            and command.author.strip().lstrip("@").lower()
            == issue_author.strip().lstrip("@").lower()
            and not config.is_whitelisted(command.author)
        ):
            # A normal submitter cannot approve their own request.
            continue
        return command
    return None
