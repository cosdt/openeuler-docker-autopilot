"""Pure deterministic router from recognized requests to workflow inputs."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from scripts.lib import upstream_evidence
from scripts.lib.intake.models import (
    IntakeContractError,
    RecognizedRequest,
    RouteDecision,
)
from scripts.lib.intake.registry import (
    OE_UPGRADE_DOMAINS,
    RegistrySnapshot,
    normalize_domain,
    normalize_os_version,
)
from scripts.lib.task_spec import TaskSpec, TaskSpecError


class RouteError(IntakeContractError):
    """Raised when a recognized request cannot be safely routed."""


_APP_RE = re.compile(r"^[A-Za-z0-9.][A-Za-z0-9 ._+\-]*$")
_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]*$")
_OS_RE = re.compile(r"^\d{2}\.\d{2}(?:-lts)?(?:-sp\d+)?$", re.IGNORECASE)


@dataclass(frozen=True)
class RoutePolicy:
    target_repo: str = "openeuler/openeuler-docker-images"
    new_image_workflow: str = "create_new_images.yml"
    upgrade_workflow: str = "upgrade_upstream_versions.yml"
    oe_upgrade_workflow: str = "monitor_oe_upgrade_issues.yml"
    new_image_build_timeout_minutes: str = ""
    new_image_prepare_timeout_minutes: str = ""


def _reject(
    request: RecognizedRequest,
    *,
    issue_number: int,
    policy: RoutePolicy,
    reason: str,
) -> RouteDecision:
    target = request.target
    key_parts = [
        request.intent or "unknown",
        policy.target_repo.lower(),
        target.app.lower(),
        target.version,
        target.os_version,
        str(issue_number),
    ]
    return RouteDecision(
        scenario="reject",
        executor_workflow="none",
        dispatch_inputs={},
        dedupe_key=":".join(part for part in key_parts if part),
        reason=reason,
    )


def _require_app(request: RecognizedRequest) -> None:
    app = request.target.app.strip()
    if not app:
        raise RouteError("app is required")
    if not _APP_RE.fullmatch(app):
        raise RouteError(f"invalid app name: {app!r}")


def _require_version(request: RecognizedRequest) -> None:
    version = request.target.version.strip()
    if not version:
        raise RouteError("version is required")
    if not _VERSION_RE.fullmatch(version):
        raise RouteError(f"invalid version: {version!r}")


def _require_os(request: RecognizedRequest) -> str:
    os_version = request.target.os_version.strip().lower()
    if not os_version:
        raise RouteError("os_version is required")
    if not _OS_RE.fullmatch(os_version):
        raise RouteError(f"unsupported openEuler version: {os_version!r}")
    return os_version


def route_request(
    request: RecognizedRequest,
    *,
    issue_number: int,
    registry: RegistrySnapshot | None = None,
    policy: RoutePolicy | None = None,
) -> RouteDecision:
    """Route one recognized request to one allowlisted workflow contract."""

    if issue_number <= 0:
        raise RouteError("issue_number must be positive")
    route_policy = policy or RoutePolicy()
    snapshot = registry or RegistrySnapshot()

    if request.intent == "unknown":
        return _reject(
            request,
            issue_number=issue_number,
            policy=route_policy,
            reason="无法识别需求意图",
        )
    if request.needs_input:
        details = []
        if request.missing_fields:
            details.append("缺少字段: " + ", ".join(request.missing_fields))
        if request.ambiguities:
            details.append("存在歧义: " + ", ".join(
                str(item.get("field") or "unknown")
                for item in request.ambiguities
            ))
        if request.confidence < 0.75:
            details.append(f"置信度过低: {request.confidence:.2f}")
        if request.clarification_question:
            details.append(request.clarification_question)
        return _reject(
            request,
            issue_number=issue_number,
            policy=route_policy,
            reason="; ".join(details) or "需求信息不足",
        )

    if request.intent == "upgrade_openeuler":
        raw_os = request.target.os_version.strip()
        os_version = normalize_os_version(raw_os)
        if not os_version:
            return _reject(
                request,
                issue_number=issue_number,
                policy=route_policy,
                reason=(
                    f"unsupported openEuler version: {raw_os!r}"
                    if raw_os
                    else "os_version is required"
                ),
            )
        scope_values = tuple(
            normalize_domain(item) or str(item).strip()
            for item in request.target.scope
            if str(item).strip()
        )
        if not scope_values or set(scope_values) == set(OE_UPGRADE_DOMAINS):
            scope_input = "all"
        else:
            scope_input = ",".join(scope_values)
        return RouteDecision(
            scenario="oe-upgrade",
            executor_workflow=route_policy.oe_upgrade_workflow,
            dispatch_inputs={
                "tracking_issue_number": str(issue_number),
                "mode": "plan",
                "oe_version": os_version,
                "scope": scope_input,
            },
            dedupe_key=f"oe-upgrade:{route_policy.target_repo.lower()}:{os_version}",
            reason="openEuler version upgrade request",
        )

    try:
        _require_app(request)
        _require_version(request)
        os_version = _require_os(request)
    except RouteError as error:
        return _reject(
            request,
            issue_number=issue_number,
            policy=route_policy,
            reason=str(error),
        )

    target = request.target
    entry = snapshot.resolve_app(target.app)
    raw_app_name = str(target.app).strip()
    if request.intent == "create_image":
        app_name = (
            entry.docker_app if entry is not None and entry.docker_app
            else raw_app_name.lower()
        )
    else:
        app_name = entry.name if entry is not None else raw_app_name
    domain = normalize_domain(target.domain)
    if not domain and entry is not None:
        domain = normalize_domain(entry.domain)
    source_url = target.source_url.strip()
    if not source_url and entry is not None:
        source_url = entry.source_url

    if request.intent == "create_image":
        if not domain:
            domain = "Others"
        try:
            task = TaskSpec.from_workflow_dispatch(
                {
                    "app": app_name.lower(),
                    "version": target.version,
                    "os_version": os_version,
                    "domain": domain,
                    "source_url": source_url,
                }
            )
        except TaskSpecError as error:
            return _reject(
                request,
                issue_number=issue_number,
                policy=route_policy,
                reason=str(error),
            )
        inputs: dict[str, object] = {
            "operation": "scenario_one",
            "app": task.app,
            "version": task.version,
            "os_version": task.os_version,
            "domain": task.domain,
            "source_url": task.source_url,
            "source_run_id": f"issue:{issue_number}",
        }
        return RouteDecision(
            scenario="new-image",
            executor_workflow=route_policy.new_image_workflow,
            dispatch_inputs=inputs,
            dedupe_key=(
                f"new-image:{route_policy.target_repo.lower()}:"
                f"{task.app}:{task.version}:{task.os_version}"
            ),
            reason="create image request",
        )

    if request.intent == "upgrade_app":
        evidence_payload: dict[str, object] = {}
        if target.evidence:
            evidence_payload = dict(
                upstream_evidence.from_issue_payload(target.evidence)
            )
        inputs = {
            "app": app_name,
            "version": target.version,
            "os_version": os_version,
            "source_url": source_url,
            "source_issue": str(issue_number),
        }
        if evidence_payload:
            inputs["evidence"] = json.dumps(
                evidence_payload,
                ensure_ascii=False,
                separators=(",", ":"),
            )
        return RouteDecision(
            scenario="version-update",
            executor_workflow=route_policy.upgrade_workflow,
            dispatch_inputs=inputs,
            dedupe_key=(
                f"upgrade:{route_policy.target_repo.lower()}:"
                f"{app_name.lower()}:{target.version}:{os_version}"
            ),
            reason="application upgrade request",
        )

    return _reject(
        request,
        issue_number=issue_number,
        policy=route_policy,
        reason=f"unsupported intent: {request.intent}",
    )
