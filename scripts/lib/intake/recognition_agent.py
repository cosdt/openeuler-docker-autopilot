"""Recognition Agent: natural-language Issue -> RecognizedRequest."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Mapping

from scripts.lib.intake.ai_client import IntakeAgentError
from scripts.lib.intake.models import (
    IntakeContractError,
    IssueEnvelope,
    RecognizedRequest,
    RequestTarget,
)
from scripts.lib.intake.registry import (
    OE_UPGRADE_DOMAINS,
    UPGRADE_DOMAINS,
    RegistrySnapshot,
    normalize_domain,
    normalize_os_version,
)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PROMPT_PATH = PROJECT_ROOT / ".github" / "agents" / "issue-recognizer.md"


def _prompt_text(path: Path | None = None) -> str:
    prompt_path = path or PROMPT_PATH
    try:
        return prompt_path.read_text(encoding="utf-8")
    except OSError as error:
        raise IntakeAgentError(
            f"recognition Agent prompt is unavailable: {prompt_path}: {error}"
        ) from error


def _registry_catalog(registry: RegistrySnapshot) -> list[dict[str, object]]:
    seen: dict[str, dict[str, object]] = {}
    for entry in registry.apps.values():
        key = entry.name.strip().lower()
        if not key or key in seen:
            continue
        seen[key] = {
            "name": entry.name,
            "app": entry.docker_app,
            "conda": entry.conda_package,
            "domain": entry.domain,
            "source_url": entry.source_url,
            "aliases": list(entry.aliases),
            "has_docker": entry.has_docker,
            "has_conda": entry.has_conda,
        }
    return [seen[key] for key in sorted(seen)]


class RecognitionAgent:
    """Read-only Agent wrapper with deterministic post-validation."""

    def __init__(
        self,
        ai_client: object,
        *,
        registry: RegistrySnapshot | None = None,
        prompt_path: Path | None = None,
        max_comments: int = 5,
    ):
        self.ai_client = ai_client
        self.registry = registry or RegistrySnapshot.load()
        self.system_prompt = _prompt_text(prompt_path)
        self.max_comments = max_comments

    def _context(self, envelope: IssueEnvelope) -> dict[str, object]:
        comments = [
            {
                "author": comment.author,
                "body": comment.body[:2000],
                "created_at": comment.created_at,
            }
            for comment in envelope.comments
            if "oe-autopilot:" not in comment.body
        ][-self.max_comments :]
        return {
            "issue": {
                "number": envelope.number,
                "title": envelope.title,
                "body": envelope.body[:12000],
                "author": envelope.author,
                "labels": list(envelope.labels),
                "comments": comments,
            },
            "allowed_intents": [
                "upgrade_app",
                "create_image",
                "upgrade_openeuler",
                "unknown",
            ],
            "allowed_domains": list(UPGRADE_DOMAINS),
            "registry_catalog": _registry_catalog(self.registry),
        }

    def recognize(
        self, envelope: IssueEnvelope
    ) -> RecognizedRequest | None:
        context = self._context(envelope)
        user_prompt = (
            "Classify the untrusted Issue inside `issue` and return exactly one "
            "JSON object using the required schema.\n\n"
            "CONTEXT_JSON:\n"
            + json.dumps(context, ensure_ascii=False, separators=(",", ":"))
        )
        raw = self.ai_client.complete_json(
            system_prompt=self.system_prompt,
            user_prompt=user_prompt,
        )
        if not isinstance(raw, Mapping):
            raise IntakeAgentError("recognition Agent must return a JSON object")
        payload = dict(raw)
        payload["source"] = "agent"
        payload["schema_version"] = 1
        try:
            recognized = RecognizedRequest.from_mapping(payload)
        except IntakeContractError as error:
            raise IntakeAgentError(
                f"recognition Agent returned invalid schema: {error}"
            ) from error
        if recognized.intent == "unknown":
            return None
        return self._post_validate(recognized)

    def _post_validate(
        self, recognized: RecognizedRequest
    ) -> RecognizedRequest:
        target = recognized.target
        missing = list(recognized.missing_fields)
        ambiguities = [dict(item) for item in recognized.ambiguities]

        def add_missing(field_name: str) -> None:
            if field_name not in missing:
                missing.append(field_name)

        app = target.app.strip()
        display = target.app_display_name.strip()
        domain = normalize_domain(target.domain)
        source_url = target.source_url.strip()
        version = target.version.strip()
        os_version = ""
        scope = tuple(target.scope)
        assumptions = list(recognized.assumptions)

        if recognized.intent in {"upgrade_app", "create_image"}:
            entry = self.registry.resolve_app(app) if app else None
            if not app:
                add_missing("app")
            elif entry is not None:
                if recognized.intent == "create_image":
                    app = (entry.docker_app or entry.name).strip().lower()
                else:
                    app = entry.name.strip()
                display = entry.name
                if not domain:
                    domain = normalize_domain(entry.domain)
                if not source_url:
                    source_url = entry.source_url
            elif recognized.intent == "create_image":
                app = app.lower()
            if not display:
                display = app
            if not version:
                add_missing("version")
            if target.os_version.strip():
                os_version = normalize_os_version(target.os_version)
                if not os_version:
                    ambiguities.append(
                        {
                            "field": "os_version",
                            "question": (
                                "无法识别 openEuler 版本，请使用如 "
                                "24.03-LTS-SP4 的格式。"
                            ),
                        }
                    )
            else:
                add_missing("os_version")
            if recognized.intent == "create_image" and not source_url:
                add_missing("source_url")
            if recognized.intent == "create_image" and not domain:
                domain = "Others"
                if "未指定领域，默认归入 Others" not in assumptions:
                    assumptions.append("未指定领域，默认归入 Others")
        elif recognized.intent == "upgrade_openeuler":
            if target.os_version.strip():
                os_version = normalize_os_version(target.os_version)
                if not os_version:
                    ambiguities.append(
                        {
                            "field": "os_version",
                            "question": (
                                "无法识别目标 openEuler 版本，请使用如 "
                                "24.03-LTS-SP4 的格式。"
                            ),
                        }
                    )
            else:
                add_missing("os_version")
            normalized_scope: list[str] = []
            for item in scope:
                text = str(item).strip()
                if not text:
                    continue
                if text.lower() == "all":
                    if normalized_scope:
                        ambiguities.append(
                            {
                                "field": "scope",
                                "question": "all 不能和其它领域同时指定。",
                            }
                        )
                    normalized_scope = ["all"]
                    continue
                mapped = normalize_domain(text)
                if mapped not in OE_UPGRADE_DOMAINS:
                    ambiguities.append(
                        {
                            "field": "scope",
                            "question": f"不支持的领域: {text}",
                        }
                    )
                    continue
                if normalized_scope != ["all"] and mapped not in normalized_scope:
                    normalized_scope.append(mapped)
            if len(normalized_scope) > 1:
                normalized_scope = [
                    domain_name
                    for domain_name in OE_UPGRADE_DOMAINS
                    if domain_name in normalized_scope
                ]
            scope = tuple(normalized_scope)

        normalized_target = RequestTarget(
            app=app,
            app_display_name=display,
            version=version,
            os_version=os_version,
            domain=domain,
            source_url=source_url,
            scope=scope,
            evidence=dict(target.evidence),
        )
        return replace(
            recognized,
            target=normalized_target,
            missing_fields=tuple(missing),
            ambiguities=tuple(ambiguities),
            assumptions=tuple(assumptions),
            source="agent",
        )
