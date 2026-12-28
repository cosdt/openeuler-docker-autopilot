import json

import pytest

from scripts.lib.intake.fast_parser import FastParseError, try_fast_parse
from scripts.lib.intake.models import (
    ClaimRecord,
    IntakeContractError,
    IssueEnvelope,
    RecognizedRequest,
    RequestTarget,
    RouteDecision,
    claim_id_for,
    request_id_for,
)
from scripts.lib.intake.registry import (
    RegistrySnapshot,
    normalize_domain,
    normalize_os_version,
)
from scripts.lib.intake.router import RoutePolicy, route_request


def _envelope(number, title, body, *, author="some-user", comments=()):
    return IssueEnvelope.from_issue(
        {
            "number": number,
            "title": title,
            "body": body,
            "state": "open",
            "author": author,
        },
        repo="openeuler/openeuler-docker-images",
        comments=comments,
    )


def test_issue_envelope_normalizes_comments_and_labels():
    envelope = IssueEnvelope.from_issue(
        {
            "number": 9,
            "title": "title",
            "body": "body",
            "state": "opened",
            "labels": [{"name": "sig/Cloud"}, "ci_successful"],
            "author": {"username": "alice"},
        },
        repo="openeuler/openeuler-docker-images",
        comments=[{"id": "3", "author": {"username": "bob"}, "body": "ok"}],
    )

    assert envelope.number == 9
    assert envelope.author == "alice"
    assert envelope.labels == ("sig/Cloud", "ci_successful")
    assert envelope.comments[0].id == 3
    assert envelope.comments[0].author == "bob"

    with pytest.raises(IntakeContractError):
        IssueEnvelope.from_issue({"number": 0}, repo="a/b")


def test_registry_normalizes_aliases_and_os_versions():
    assert normalize_domain("数据库") == "Database"
    assert normalize_domain("cloudnative") == "Cloud"
    assert normalize_domain("unknown") == ""
    assert normalize_os_version("24.03 LTS SP4") == "24.03-lts-sp4"
    assert normalize_os_version("openEuler 24.03-lts-sp4") == "24.03-lts-sp4"
    assert normalize_os_version("24.03") == "24.03"
    assert normalize_os_version("bad") == ""

    snapshot = RegistrySnapshot.load()
    entry = snapshot.resolve_app("k8s")
    if entry is not None:
        assert entry.canonical_app
    python_entry = snapshot.resolve_app("cpython")
    if python_entry is not None:
        assert python_entry.name.lower() == "python"


def test_fast_path_resolves_display_name_to_canonical_docker_app():
    new_image = try_fast_parse(
        _envelope(
            4,
            "【新增镜像需求】add Apache HTTP Server on openEuler",
            "| 字段 | 值 |\n"
            "| :--- | :--- |\n"
            "| **软件名** | Apache HTTP Server |\n"
            "| **源码仓库** | https://github.com/apache/httpd |\n"
            "| **软件版本** | 2.4.72 |\n"
            "| **openEuler 版本** | 24.03-LTS-SP4 |\n",
        ),
        registry=RegistrySnapshot.load(),
    )
    assert new_image is not None
    assert new_image.intent == "create_image"
    assert new_image.target.app == "httpd"
    assert new_image.target.app_display_name == "Apache HTTP Server"
    assert new_image.target.version == "2.4.72"
    assert new_image.target.domain == "Others"


def test_fast_path_parses_all_three_legacy_scenarios():
    new_image = try_fast_parse(
        _envelope(
            1,
            "【自动升级需求】add kvrocks 2.16.0 docker image on openEuler 24.03-LTS-SP4",
            "**软件包名称（Package Name）：** kvrocks\n"
            "**源码仓库（Source Repository）：** "
            "https://github.com/apache/kvrocks/tree/v2.16.0\n"
            "**所属领域（Domain）：** Database\n",
        )
    )
    assert new_image is not None
    assert new_image.intent == "create_image"
    assert new_image.target.app == "kvrocks"
    assert new_image.target.domain == "Database"
    assert new_image.source == "fast_path"

    upgrade = try_fast_parse(
        _envelope(
            2,
            "【自动升级需求】upgrade grpc to 1.85.4 on openEuler 24.03-lts-sp4",
            "软件名: grpc\n源码仓库: https://github.com/grpc/grpc\n软件版本: 1.85.4\n"
            "门禁路径: .github/workflows/ci.yml\n测试深度: smoke\n",
        )
    )
    assert upgrade is not None
    assert upgrade.intent == "upgrade_app"
    assert upgrade.target.source_url == "https://github.com/grpc/grpc"
    assert upgrade.target.evidence["software"]["name"] == "grpc"

    oe_upgrade = try_fast_parse(
        _envelope(
            3,
            "【自动升级需求】upgrade openEuler to 24.03-LTS-SP4",
            "**openEuler 目标版本（Target openEuler Version）：** 24.03-lts-sp4\n"
            "**Scope：** HPC,Database\n",
        )
    )
    assert oe_upgrade is not None
    assert oe_upgrade.intent == "upgrade_openeuler"
    assert oe_upgrade.target.os_version == "24.03-lts-sp4"
    assert oe_upgrade.target.scope == ("Database", "HPC")


def test_fast_path_returns_none_for_natural_language_and_rejects_bad_templates():
    assert try_fast_parse(_envelope(4, "帮我升级 nginx 到 1.27.2", "")) is None
    with pytest.raises(FastParseError):
        try_fast_parse(
            _envelope(
                5,
                "【自动升级需求】upgrade grpc to 1.85.4 on openEuler 24.03-lts-sp4",
                "只有一句话",
            )
        )
    with pytest.raises(FastParseError):
        try_fast_parse(_envelope(6, "【自动升级需求】没有场景", ""))


def test_router_maps_all_three_scenarios_to_workflow_inputs():
    policy = RoutePolicy()
    create = RecognizedRequest(
        intent="create_image",
        target=RequestTarget(
            app="kvrocks",
            version="2.16.0",
            os_version="24.03-lts-sp4",
            domain="Database",
            source_url="https://github.com/apache/kvrocks/tree/v2.16.0",
        ),
    )
    decision = route_request(create, issue_number=61, policy=policy)
    assert decision.scenario == "new-image"
    assert decision.executor_workflow == policy.new_image_workflow
    assert decision.dispatch_inputs["operation"] == "scenario_one"
    assert decision.dispatch_inputs["source_run_id"] == "issue:61"
    assert decision.dispatch_inputs["app"] == "kvrocks"

    upgrade = RecognizedRequest(
        intent="upgrade_app",
        target=RequestTarget(
            app="grpc",
            version="1.85.4",
            os_version="24.03-lts-sp4",
            source_url="https://github.com/grpc/grpc",
            evidence={"software": {"name": "grpc", "version": "1.85.4"}},
        ),
    )
    decision = route_request(upgrade, issue_number=62, policy=policy)
    assert decision.scenario == "version-update"
    assert decision.dispatch_inputs["app"] == "grpc"
    assert decision.dispatch_inputs["source_issue"] == "62"
    assert (
        json.loads(decision.dispatch_inputs["evidence"])["raw"]["software"]["name"]
        == "grpc"
    )
    assert decision.dedupe_key == (
        "upgrade:openeuler/openeuler-docker-images:grpc:1.85.4:24.03-lts-sp4"
    )

    oe_upgrade = RecognizedRequest(
        intent="upgrade_openeuler",
        target=RequestTarget(os_version="24.03-lts-sp4", scope=("HPC",)),
    )
    decision = route_request(oe_upgrade, issue_number=63, policy=policy)
    assert decision.scenario == "oe-upgrade"
    assert decision.executor_workflow == policy.oe_upgrade_workflow
    assert decision.dispatch_inputs == {
        "tracking_issue_number": "63",
        "mode": "plan",
        "oe_version": "24.03-lts-sp4",
        "scope": "HPC",
    }


def test_router_rejects_missing_input_and_invalid_values():
    policy = RoutePolicy()
    missing = RecognizedRequest(
        intent="upgrade_app",
        target=RequestTarget(app="nginx"),
        missing_fields=("version", "os_version"),
    )
    decision = route_request(missing, issue_number=70, policy=policy)
    assert decision.scenario == "reject"
    assert "version" in decision.reason

    invalid = RecognizedRequest(
        intent="create_image",
        target=RequestTarget(
            app="bad/app",
            version="1.0",
            os_version="24.03-lts-sp4",
            source_url="http://example.com",
        ),
    )
    decision = route_request(invalid, issue_number=71, policy=policy)
    assert decision.scenario == "reject"
    assert "invalid app" in decision.reason


def test_claim_models_are_serializable_and_hash_stable():
    request = RecognizedRequest(
        intent="upgrade_app",
        target=RequestTarget(app="istio", version="1.32.2", os_version="24.03-lts-sp4"),
        confidence=0.9,
        source="agent",
    )
    payload = json.loads(request.to_json())
    assert RecognizedRequest.from_mapping(payload).to_dict() == request.to_dict()
    assert request_id_for(request).startswith("req-")
    assert claim_id_for(1829, "upgrade:x") == claim_id_for(1829, "upgrade:x")

    record = ClaimRecord(
        claim_id=claim_id_for(1829, "upgrade:x"),
        issue_number=1829,
        dedupe_key="upgrade:x",
        state="pending_approval",
        scenario="version-update",
        executor_workflow="upgrade_upstream_versions.yml",
        dispatch_inputs={"app": "istio"},
        request_id="req-abc",
        created_at="2026-12-18T00:00:00Z",
        updated_at="2026-12-18T00:00:00Z",
    )
    updated = record.with_state(
        "approved", now="2026-12-18T00:01:00Z", approved_by="maintainer"
    )
    assert updated.state == "approved"
    assert updated.approved_by == "maintainer"
    assert updated.history[-1]["state"] == "approved"
    assert ClaimRecord.from_mapping(updated.to_dict()).to_dict() == updated.to_dict()

    decision = RouteDecision(
        scenario="reject",
        executor_workflow="none",
        dispatch_inputs={},
        dedupe_key="x",
        reason="bad",
    )
    assert RouteDecision.from_mapping(decision.to_dict()).to_dict() == decision.to_dict()
