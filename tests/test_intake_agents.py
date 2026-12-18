import json
from datetime import datetime

import pytest

from scripts.lib.intake.ai_client import (
    IntakeAgentError,
    OpenAICompatibleAgentClient,
    extract_json_object,
)
from scripts.lib.intake.approval import ApprovalConfig
from scripts.lib.intake.claim_agent import ClaimAgent
from scripts.lib.intake.claim_store import InMemoryClaimStore
from scripts.lib.intake.models import (
    ClaimPlan,
    IssueEnvelope,
    RecognizedRequest,
    RequestTarget,
    RouteDecision,
)
from scripts.lib.intake.recognition_agent import RecognitionAgent
from scripts.lib.intake.registry import RegistrySnapshot
from scripts.lib.intake.router import RoutePolicy, route_request
from scripts.lib.intake.service import IntakeService


class FakeAIClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def complete_json(self, *, system_prompt, user_prompt):
        self.calls.append((system_prompt, user_prompt))
        if not self.responses:
            raise AssertionError("unexpected AI call")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def _envelope(number, title, body, author="alice", comments=()):
    return IssueEnvelope.from_issue(
        {
            "number": number,
            "title": title,
            "body": body,
            "state": "open",
            "author": {"username": author},
        },
        repo="openeuler/openeuler-docker-images",
        comments=comments,
    )


def test_extract_json_object_handles_fences_and_prose():
    assert extract_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json_object('prefix {"a": 2} suffix') == {"a": 2}
    with pytest.raises(IntakeAgentError):
        extract_json_object("not json")


def test_openai_client_uses_shared_provider_config_and_parses_response():
    requests = []

    def post(url, headers, body, timeout):
        requests.append((url, headers, body, timeout))
        return {
            "choices": [
                {"message": {"content": '```json\n{"intent":"unknown"}\n```'}}
            ]
        }

    client = OpenAICompatibleAgentClient(
        model="gateway/deepseek-v4-pro",
        provider_id="gateway",
        base_url="https://gateway.example/v1",
        api_key="secret",
        timeout_seconds=12,
        http_post=post,
    )
    result = client.complete_json(
        system_prompt="system", user_prompt="user"
    )
    assert result == {"intent": "unknown"}
    url, headers, body, timeout = requests[0]
    assert url == "https://gateway.example/v1/chat/completions"
    assert headers["Authorization"] == "Bearer secret"
    assert body["model"] == "deepseek-v4-pro"
    assert body["messages"][0]["role"] == "system"
    assert timeout == 12


def test_openai_client_requires_api_key():
    with pytest.raises(IntakeAgentError, match="AI_API_KEY"):
        OpenAICompatibleAgentClient(
            model="gateway/x",
            provider_id="gateway",
            base_url="https://example/v1",
            api_key="",
        )


def test_recognition_agent_parses_natural_language_and_enriches_registry():
    registry = RegistrySnapshot.load()
    ai = FakeAIClient(
        [
            {
                "intent": "upgrade_app",
                "target": {
                    "app": "istio",
                    "version": "1.32.2",
                    "os_version": "24.03 LTS SP4",
                    "domain": "",
                    "source_url": "",
                },
                "confidence": 0.92,
                "missing_fields": [],
                "ambiguities": [],
                "assumptions": [],
                "clarification_question": "",
            }
        ]
    )
    agent = RecognitionAgent(ai, registry=registry)
    envelope = _envelope(
        200, "帮我把 istio 升级到 1.32.2，用 24.03 LTS SP4", ""
    )
    recognized = agent.recognize(envelope)
    assert recognized is not None
    assert recognized.intent == "upgrade_app"
    assert recognized.target.version == "1.32.2"
    assert recognized.target.os_version == "24.03-lts-sp4"
    assert recognized.target.domain == "Cloud"
    assert recognized.source == "agent"
    assert "registry_catalog" in ai.calls[0][1]


def test_recognition_agent_returns_none_for_unrelated_issue():
    ai = FakeAIClient(
        [
            {
                "intent": "unknown",
                "target": {},
                "confidence": 0.1,
                "missing_fields": [],
                "ambiguities": [],
                "assumptions": [],
                "clarification_question": "",
            }
        ]
    )
    agent = RecognitionAgent(ai, registry=RegistrySnapshot.load())
    assert agent.recognize(_envelope(201, "构建失败", "日志如下")) is None


def test_recognition_agent_marks_missing_fields_and_routes_oe_natural_language():
    ai = FakeAIClient(
        [
            {
                "intent": "upgrade_app",
                "target": {"app": "nginx"},
                "confidence": 0.8,
                "missing_fields": [],
            },
            {
                "intent": "upgrade_openeuler",
                "target": {"os_version": "24.03 LTS SP4", "scope": ["HPC"]},
                "confidence": 0.9,
            },
        ]
    )
    agent = RecognitionAgent(ai, registry=RegistrySnapshot.load())
    missing = agent.recognize(_envelope(202, "升级 nginx", ""))
    assert missing is not None
    assert {"version", "os_version"}.issubset(
        set(missing.missing_fields)
    )

    oe = agent.recognize(
        _envelope(203, "把 openEuler 镜像升级到 24.03 LTS SP4，只做 HPC", "")
    )
    assert oe is not None
    decision = route_request(
        oe, issue_number=203, policy=RoutePolicy()
    )
    assert decision.scenario == "oe-upgrade"
    assert decision.dispatch_inputs["oe_version"] == "24.03-lts-sp4"
    assert decision.dispatch_inputs["scope"] == "HPC"


def test_claim_agent_review_and_dedupe_key_override():
    decision = RouteDecision(
        scenario="version-update",
        executor_workflow="upgrade_upstream_versions.yml",
        dispatch_inputs={"app": "istio"},
        dedupe_key="upgrade:repo:istio:1.32.2:24.03-lts-sp4",
        reason="upgrade",
    )
    ai = FakeAIClient(
        [
            {
                "action": "pending_approval",
                "dedupe_key": "model-invented-key",
                "reason_code": "new_request",
                "requires_human_approval": True,
                "user_message": "将升级 Istio 到 1.32.2。",
                "confidence": 0.9,
            }
        ]
    )
    agent = ClaimAgent(ai)
    plan = agent.review(
        envelope=_envelope(204, "升级 istio", ""),
        recognized=RecognizedRequest(
            intent="upgrade_app",
            target=RequestTarget(app="istio", version="1.32.2"),
            source="agent",
        ),
        decision=decision,
    )
    assert isinstance(plan, ClaimPlan)
    assert plan.dedupe_key == decision.dedupe_key
    assert plan.action == "pending_approval"
    assert plan.user_message == "将升级 Istio 到 1.32.2。"


class NaturalClient:
    def __init__(self, issues, comments=None):
        self.issues = list(issues)
        self.comments = comments or {}
        self.created = []

    def list_issues(self, **kwargs):
        return [dict(issue) for issue in self.issues]

    def get_issue(self, **kwargs):
        return dict(self.issues[0])

    def list_issue_comments(self, **kwargs):
        return list(self.comments.get(kwargs["number"], []))

    def create_issue_comment(self, **kwargs):
        self.created.append(kwargs)
        return {"id": len(self.created)}


def test_service_uses_recognition_and_claim_agents_for_natural_language():
    issue = {
        "number": 210,
        "title": "帮我把 istio 升级到 1.32.2，用 24.03 LTS SP4",
        "body": "",
        "state": "open",
        "author": {"username": "alice"},
    }
    client = NaturalClient([issue])
    store = InMemoryClaimStore()
    dispatch_calls = []
    ai = FakeAIClient(
        [
            {
                "intent": "upgrade_app",
                "target": {
                    "app": "istio",
                    "version": "1.32.2",
                    "os_version": "24.03 LTS SP4",
                },
                "confidence": 0.93,
            },
            {
                "action": "pending_approval",
                "dedupe_key": "ignored-by-agent",
                "reason_code": "new_request",
                "requires_human_approval": True,
                "user_message": "将升级 Istio 到 1.32.2。",
                "confidence": 0.9,
            },
        ]
    )
    registry = RegistrySnapshot.load()
    recognizer = RecognitionAgent(ai, registry=registry)
    claimer = ClaimAgent(ai)
    fixed = datetime.fromisoformat("2026-12-18T00:00:00+00:00")
    service = IntakeService(
        client=client,
        store=store,
        target_repo="openeuler/openeuler-docker-images",
        registry=registry,
        approval_config=ApprovalConfig.load(),
        route_policy=RoutePolicy(),
        dispatch_workflow=lambda workflow, inputs, number: dispatch_calls.append(
            (workflow, dict(inputs), number)
        ),
        recognize_fallback=recognizer.recognize,
        claim_agent=claimer.review,
        clock=lambda: fixed,
    )
    summary = service.run(max_issues=3)
    assert dispatch_calls == []
    claim = store.list_all()[0].record
    assert claim.state == "pending_approval"
    assert claim.scenario == "version-update"
    assert summary["pending_approval"][0]["issue_number"] == 210
    comment = client.created[0]["body"]
    assert (
        "- **已受理**：将 Istio 镜像基于openEuler 24.03-LTS-SP4升级到 1.32.2"
        in comment
    )
    for hidden in (
        "Executor",
        "Scope",
        "识别假设",
        "识别方式",
        "Claim Agent 提示",
    ):
        assert hidden not in comment


def test_unknown_natural_issue_is_cached_as_ignored():
    client = NaturalClient(
        [
            {
                "number": 211,
                "title": "构建失败",
                "body": "请帮忙看看日志",
                "state": "open",
                "author": {"username": "alice"},
            }
        ]
    )
    store = InMemoryClaimStore()
    calls = {"count": 0}

    def fallback(envelope):
        calls["count"] += 1
        return None

    service = IntakeService(
        client=client,
        store=store,
        target_repo="openeuler/openeuler-docker-images",
        approval_config=ApprovalConfig.load(),
        route_policy=RoutePolicy(),
        dispatch_workflow=lambda *args: None,
        recognize_fallback=fallback,
    )
    service.run(max_issues=3)
    service.run(max_issues=3)
    assert calls["count"] == 1
    assert store.list_all()[0].record.state == "ignored"


def test_service_claim_agent_can_link_semantic_duplicate():
    issues = [
        {
            "number": 220,
            "title": "【自动升级需求】upgrade grpc to 1.85.4 on openEuler 24.03-lts-sp4",
            "body": (
                "软件名: grpc\n源码仓库: https://github.com/grpc/grpc\n"
                "软件版本: 1.85.4\n门禁路径: .github/workflows/ci.yml\n"
                "测试深度: smoke\n"
            ),
            "state": "open",
            "author": {"username": "openeuler-upgrade-bot"},
        },
        {
            "number": 221,
            "title": "帮我把 grpc 升级到 1.85.4（24.03 LTS SP4）",
            "body": "",
            "state": "open",
            "author": {"username": "openeuler-upgrade-bot"},
        },
    ]
    client = NaturalClient(issues)
    store = InMemoryClaimStore()
    dispatch_calls = []
    claim_ai = FakeAIClient(
        [
            {
                "action": "claim",
                "dedupe_key": "same",
                "reason_code": "new_request",
                "requires_human_approval": False,
                "user_message": "升级 grpc",
                "confidence": 0.95,
            },
            {
                "action": "duplicate",
                "dedupe_key": "same",
                "reason_code": "duplicate",
                "requires_human_approval": False,
                "user_message": "与 #220 重复",
                "linked_issue": 220,
                "confidence": 0.95,
            },
        ]
    )
    recognizer = RecognitionAgent(
        FakeAIClient(
            [
                {
                    "intent": "upgrade_app",
                    "target": {
                        "app": "grpc",
                        "version": "1.85.4",
                        "os_version": "24.03 LTS SP4",
                    },
                    "confidence": 0.95,
                }
            ]
        ),
        registry=RegistrySnapshot.load(),
    )
    claimer = ClaimAgent(claim_ai)
    service = IntakeService(
        client=client,
        store=store,
        target_repo="openeuler/openeuler-docker-images",
        approval_config=ApprovalConfig.load(),
        route_policy=RoutePolicy(),
        dispatch_workflow=lambda workflow, inputs, number: dispatch_calls.append(
            (workflow, inputs, number)
        ),
        recognize_fallback=recognizer.recognize,
        claim_agent=claimer.review,
    )
    summary = service.run(max_issues=5)
    assert len(dispatch_calls) == 1
    assert summary["duplicates"][0]["issue_number"] == 221
    assert summary["duplicates"][0]["linked_issue"] == 220
