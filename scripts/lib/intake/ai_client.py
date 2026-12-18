"""OpenAI-compatible client for the intake recognition/claim agents.

Uses the exact same model/provider/base URL/key configuration as the scenario
agents (`scripts/lib/ai_provider.py`), without starting the heavier OpenCode
workspace runner for a short JSON classification call.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Callable, Mapping

from scripts.lib import ai_provider
from scripts.lib.intake.models import IntakeContractError


class IntakeAgentError(IntakeContractError):
    """Raised when an intake Agent call or JSON contract fails."""


_JSON_OBJECT_RE = re.compile(r"\{[\s\S]*\}")
_FENCE_RE = re.compile(r"^```(?:json)?\s*([\s\S]*?)\s*```$", re.IGNORECASE)


PostFn = Callable[
    [str, Mapping[str, str], Mapping[str, object], float],
    object,
]


def _default_post(
    url: str,
    headers: Mapping[str, str],
    body: Mapping[str, object],
    timeout_seconds: float,
) -> object:
    request = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers=dict(headers),
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
        return json.loads(response.read().decode("utf-8"))


def _timeout_seconds() -> float:
    raw = os.environ.get("INTAKE_AI_TIMEOUT_MS", "").strip()
    if raw:
        try:
            value = int(raw)
            if value > 0:
                return value / 1000.0
        except ValueError:
            pass
    return 180.0


def _model_id(model: str, provider_id: str) -> str:
    prefix, separator, remainder = model.partition("/")
    if separator and prefix == provider_id and remainder:
        return remainder
    return model


def extract_json_object(content: object) -> Mapping[str, object]:
    """Extract one JSON object from model text (allowing code fences)."""

    if isinstance(content, Mapping):
        return content
    text = str(content or "").strip()
    if not text:
        raise IntakeAgentError("Agent returned empty content")
    fence = _FENCE_RE.match(text)
    if fence is not None:
        text = fence.group(1).strip()
    candidates = [text]
    match = _JSON_OBJECT_RE.search(text)
    if match is not None and match.group(0) != text:
        candidates.append(match.group(0))
    for candidate in candidates:
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, Mapping):
            return payload
    raise IntakeAgentError("Agent response is not a valid JSON object")


class OpenAICompatibleAgentClient:
    """Small chat-completions wrapper honoring the shared AI provider config."""

    def __init__(
        self,
        *,
        model: str | None = None,
        provider_id: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout_seconds: float | None = None,
        http_post: PostFn | None = None,
    ):
        self.model = (model or ai_provider.model()).strip()
        self.provider_id = (provider_id or ai_provider.provider_id()).strip()
        self.base_url = (base_url or ai_provider.base_url()).strip().rstrip("/")
        self._api_key = (
            api_key if api_key is not None else ai_provider.api_key()
        ).strip()
        self.timeout_seconds = (
            timeout_seconds
            if timeout_seconds is not None
            else _timeout_seconds()
        )
        if not self._api_key:
            raise IntakeAgentError(
                "AI_API_KEY (or DEEPSEEK_API_KEY) is required for intake agents"
            )
        if not self.base_url:
            raise IntakeAgentError("OPENAI_BASE_URL is required for intake agents")
        if not self.model:
            raise IntakeAgentError("AI_MODEL is required for intake agents")
        self._http_post = http_post or _default_post

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
    ) -> Mapping[str, object]:
        url = f"{self.base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        body = {
            "model": _model_id(self.model, self.provider_id),
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0,
            "stream": False,
        }
        try:
            payload = self._http_post(
                url, headers, body, self.timeout_seconds
            )
        except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as error:
            detail = str(error).replace(self._api_key, "REDACTED")
            raise IntakeAgentError(f"intake Agent request failed: {detail}") from error
        if not isinstance(payload, Mapping):
            raise IntakeAgentError("intake Agent response must be a JSON object")
        choices = payload.get("choices")
        if not isinstance(choices, list) or not choices:
            raise IntakeAgentError("intake Agent response has no choices")
        first = choices[0]
        message = first.get("message") if isinstance(first, Mapping) else None
        content = message.get("content") if isinstance(message, Mapping) else None
        return extract_json_object(content)
