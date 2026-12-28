"""Deterministic fast path for the legacy structured Issue templates."""

from __future__ import annotations

from scripts.harness.parse_issue import (
    IssueParseError,
    parse_issue_request,
    parse_upgrade_issue_request,
)
from scripts.lib.intake.models import (
    IntakeContractError,
    IssueEnvelope,
    RecognizedRequest,
    RequestTarget,
)
from scripts.lib.intake.registry import RegistrySnapshot, normalize_domain
from scripts.lib.issue_router import (
    SCENARIO_NEW_IMAGE,
    SCENARIO_OE_UPGRADE,
    SCENARIO_UPGRADE,
    IssueRoutingError,
    route_issue,
)
from scripts.lib.oe_upgrade_contract import (
    UpgradeContractError,
    parse_upgrade_issue,
)


class FastParseError(IntakeContractError):
    """Raised when a template-shaped Issue cannot form a valid request."""


def try_fast_parse(
    envelope: IssueEnvelope,
    *,
    registry: RegistrySnapshot | None = None,
) -> RecognizedRequest | None:
    """Parse a structured template Issue, returning None for non-templates.

    A title matching a known template prefix but failing field validation
    raises :class:`FastParseError` so callers can reject it with the original
    diagnostics instead of asking a model to guess.
    """

    title = envelope.title.strip()
    try:
        scenario = route_issue(title)
    except IssueRoutingError:
        if (
            title.startswith("【自动升级需求】")
            or title.startswith("【新建镜像需求】")
            or title.startswith("【新增镜像需求】")
        ):
            # Template-looking titles with unsupported suffixes must stay
            # rejected, matching the previous router behavior.
            raise FastParseError("无法判断场景：不支持的 Issue 标题格式")
        return None

    snapshot = registry or RegistrySnapshot()
    try:
        if scenario == SCENARIO_NEW_IMAGE:
            fields = parse_issue_request(title, envelope.body)
            app = str(fields["package_name"]).strip()
            entry = snapshot.resolve_app(app)
            domain = normalize_domain(fields.get("domain")) or str(
                fields.get("domain") or ""
            )
            if not domain:
                domain = entry.domain if entry else ""
            canonical_app = (
                entry.docker_app
                if entry is not None and entry.docker_app
                else app.lower()
            )
            return RecognizedRequest(
                intent="create_image",
                target=RequestTarget(
                    app=canonical_app,
                    app_display_name=entry.name if entry else app,
                    version=str(fields["app_version"]).strip(),
                    os_version=str(fields["os_version"]).strip().lower(),
                    domain=domain,
                    source_url=str(fields["source_repo_url"]).strip(),
                ),
                confidence=1.0,
                source="fast_path",
            )
        if scenario == SCENARIO_UPGRADE:
            fields = parse_upgrade_issue_request(title, envelope.body)
            app = str(fields["app"]).strip()
            entry = snapshot.resolve_app(app)
            return RecognizedRequest(
                intent="upgrade_app",
                target=RequestTarget(
                    app=app,
                    app_display_name=entry.name if entry else app,
                    version=str(fields["version"]).strip(),
                    os_version=str(fields["os_version"]).strip().lower(),
                    domain=entry.domain if entry else "",
                    source_url=str(fields["source_url"]).strip(),
                    evidence=dict(fields.get("evidence") or {}),
                ),
                confidence=1.0,
                source="fast_path",
            )
        options = parse_upgrade_issue(
            envelope.number,
            title,
            envelope.body,
            mode="plan",
        )
        return RecognizedRequest(
            intent="upgrade_openeuler",
            target=RequestTarget(
                os_version=options.oe_version,
                scope=tuple(options.scope),
            ),
            confidence=1.0,
            source="fast_path",
        )
    except (IssueParseError, UpgradeContractError) as error:
        raise FastParseError(str(error)) from error
