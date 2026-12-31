from datetime import datetime, timezone

import pytest

from scripts.lib.intake.approval import ApprovalConfig
from scripts.lib.intake.claim_store import InMemoryClaimStore
from scripts.lib.intake.models import RecognizedRequest, RequestTarget, request_id_for
from scripts.lib.intake.renderer import ACCEPTED_COMMENT_MARKER
from scripts.lib.intake.router import RoutePolicy
from scripts.lib.intake.service import IntakeService


UPGRADE_TITLE = "【自动升级需求】upgrade grpc to 1.85.4 on openEuler 24.03-lts-sp4"
UPGRADE_BODY = (
    "软件名: grpc\n"
    "源码仓库: https://github.com/grpc/grpc\n"
    "软件版本: 1.85.4\n"
    "门禁路径: .github/workflows/ci.yml\n"
    "测试深度: smoke\n"
)
NEW_IMAGE_TITLE = (
    "【自动升级需求】add kvrocks 2.16.0 docker image on openEuler 24.03-LTS-SP4"
)
NEW_IMAGE_BODY = (
    "**软件包名称（Package Name）：** kvrocks\n"
    "**源码仓库（Source Repository）：** "
    "https://github.com/apache/kvrocks/tree/v2.16.0\n"
    "**所属领域（Domain）：** Database\n"
)


class FakeGitCodeClient:
    def __init__(self, issues, *, comments=None, fail_comments_for=()):
        self.issues = [dict(issue) for issue in issues]
        self.comments = {key: list(value) for key, value in (comments or {}).items()}
        self.fail_comments_for = set(fail_comments_for)
        self.created_comments = []
        self.calls = []
        self.pulls = {}

    def list_issues(self, **kwargs):
        self.calls.append(("list_issues", kwargs))
        if kwargs.get("state") != "open":
            raise AssertionError("intake must scan open issues")
        return [dict(issue) for issue in self.issues if issue.get("state", "open") == "open"]

    def get_issue(self, **kwargs):
        self.calls.append(("get_issue", kwargs))
        return next(
            dict(issue) for issue in self.issues if issue["number"] == kwargs["number"]
        )

    def list_issue_comments(self, **kwargs):
        self.calls.append(("list_issue_comments", kwargs))
        number = kwargs["number"]
        if number in self.fail_comments_for:
            raise RuntimeError("GitCode API 503")
        return [dict(comment) for comment in self.comments.get(number, [])]

    def create_issue_comment(self, **kwargs):
        self.calls.append(("create_issue_comment", kwargs))
        self.created_comments.append(dict(kwargs))
        self.comments.setdefault(kwargs["number"], []).append(
            {"id": 900 + len(self.created_comments), "body": kwargs["body"], "author": {"username": "bot"}}
        )
        return {"id": 900 + len(self.created_comments)}

    def update_issue_comment(self, **kwargs):
        self.calls.append(("update_issue_comment", kwargs))
        for comment in self.comments.get(kwargs["comment_id"], []):
            if comment.get("id") == kwargs["comment_id"]:
                comment["body"] = kwargs["body"]
                break
        # Also support comments stored under issue keys, not only comment ids.
        for items in self.comments.values():
            for comment in items:
                if comment.get("id") == kwargs["comment_id"]:
                    comment["body"] = kwargs["body"]
                    return {}
        return {}

    def list_issue_pull_requests(self, **kwargs):
        return list(self.pulls.get(kwargs["number"], []))


def _issue(number, title, body, *, author="openeuler-upgrade-bot", state="open"):
    return {
        "number": number,
        "title": title,
        "body": body,
        "state": state,
        "issue_state": "新建",
        "author": {"username": author},
        "html_url": f"https://gitcode.com/openeuler/openeuler-docker-images/issues/{number}",
    }


def _service(client, *, store=None, fallback=None, now="2026-12-18T00:00:00Z"):
    fixed = datetime.fromisoformat(now.replace("Z", "+00:00"))
    dispatch_calls = []

    def dispatch(workflow, inputs, issue_number):
        dispatch_calls.append((workflow, dict(inputs), issue_number))

    service = IntakeService(
        client=client,
        store=store or InMemoryClaimStore(),
        target_repo="openeuler/openeuler-docker-images",
        approval_config=ApprovalConfig.load(),
        route_policy=RoutePolicy(),
        dispatch_workflow=dispatch,
        recognize_fallback=fallback,
        clock=lambda: fixed,
    )
    return service, dispatch_calls


def test_whitelisted_template_issue_auto_dispatches_once():
    client = FakeGitCodeClient([_issue(101, UPGRADE_TITLE, UPGRADE_BODY)])
    store = InMemoryClaimStore()
    service, dispatch_calls = _service(client, store=store)

    first = service.run(max_issues=3)
    assert len(dispatch_calls) == 1
    workflow, inputs, number = dispatch_calls[0]
    assert workflow == "upgrade_upstream_versions.yml"
    assert inputs["app"] == "grpc"
    assert inputs["source_issue"] == "101"
    assert number == 101
    assert first["dispatched"][0]["issue_number"] == 101
    assert any(
        ACCEPTED_COMMENT_MARKER in comment["body"]
        for comment in client.created_comments
    )
    claim = store.get(first["claims"][0]["claim_id"])
    assert claim.record.state == "dispatched"

    second = service.run(max_issues=3)
    assert len(dispatch_calls) == 1
    assert second["skipped"]


def test_whitelisted_new_image_and_oe_upgrade_claim_without_oe_dispatch():
    oe_title = "【自动升级需求】upgrade openEuler to 24.03-LTS-SP4"
    oe_body = (
        "**openEuler 目标版本（Target openEuler Version）：** 24.03-lts-sp4\n"
        "**Scope：** all\n"
    )
    client = FakeGitCodeClient(
        [
            _issue(102, NEW_IMAGE_TITLE, NEW_IMAGE_BODY),
            _issue(103, oe_title, oe_body),
        ]
    )
    store = InMemoryClaimStore()
    service, dispatch_calls = _service(client, store=store)

    summary = service.run(max_issues=5)
    assert len(dispatch_calls) == 1
    assert dispatch_calls[0][0] == "create_new_images.yml"
    assert len(summary["dispatched"]) == 2
    oe_entry = next(
        item for item in summary["dispatched"] if item["issue_number"] == 103
    )
    assert oe_entry["manual"] is True
    assert oe_entry["workflow"] == ""
    oe_claim = store.get(oe_entry["claim_id"])
    assert oe_claim.record.state == "claimed"
    assert any(
        "已认领" in comment["body"] and ACCEPTED_COMMENT_MARKER in comment["body"]
        for comment in client.created_comments
        if comment["number"] == 103
    )


def test_ordinary_user_requires_maintainer_approval():
    client = FakeGitCodeClient(
        [_issue(110, UPGRADE_TITLE, UPGRADE_BODY, author="alice")]
    )
    store = InMemoryClaimStore()
    service, dispatch_calls = _service(client, store=store)

    first = service.run(max_issues=3)
    assert dispatch_calls == []
    claim = store.list_all()[0].record
    assert claim.state == "pending_approval"
    pending_comment = client.created_comments[0]["body"]
    assert "autopilot approve" in pending_comment
    request_id = claim.request_id
    assert request_id in pending_comment
    assert first["pending_approval"][0]["issue_number"] == 110

    # Non-approver approval is ignored.
    client.comments[110].append(
        {
            "id": 1,
            "author": {"username": "alice"},
            "body": f"/autopilot approve {request_id}",
        }
    )
    second = service.run(max_issues=3)
    assert dispatch_calls == []
    assert store.list_all()[0].record.state == "pending_approval"

    # Maintainer approval dispatches exactly once.
    client.comments[110].append(
        {
            "id": 2,
            "author": {"username": "duguhaotian"},
            "body": f"/autopilot approve {request_id}",
        }
    )
    third = service.run(max_issues=3)
    assert len(dispatch_calls) == 1
    claim = store.list_all()[0].record
    assert claim.state == "dispatched"
    assert claim.approved_by == "duguhaotian"
    assert third["dispatched"][0]["issue_number"] == 110

    # Re-scan does not re-dispatch after approval.
    service.run(max_issues=3)
    assert len(dispatch_calls) == 1


def test_maintainer_reject_prevents_dispatch():
    client = FakeGitCodeClient(
        [_issue(111, UPGRADE_TITLE, UPGRADE_BODY, author="alice")]
    )
    store = InMemoryClaimStore()
    service, dispatch_calls = _service(client, store=store)
    service.run(max_issues=3)
    claim = store.list_all()[0].record
    client.comments[111].append(
        {
            "id": 3,
            "author": {"username": "feijianqiang"},
            "body": f"/autopilot reject {claim.request_id} 版本已有 PR",
        }
    )
    summary = service.run(max_issues=3)
    assert dispatch_calls == []
    assert store.list_all()[0].record.state == "rejected"
    assert summary["rejected"][0]["issue_number"] == 111
    assert "自动处理未启动" in client.created_comments[-1]["body"]


def test_comment_read_failure_is_fail_closed():
    client = FakeGitCodeClient(
        [_issue(120, UPGRADE_TITLE, UPGRADE_BODY)],
        fail_comments_for={120},
    )
    store = InMemoryClaimStore()
    service, dispatch_calls = _service(client, store=store)
    summary = service.run(max_issues=3)
    assert dispatch_calls == []
    assert store.list_all() == []
    assert summary["errors"]
    assert summary["errors"][0]["issue_number"] == 120


def test_legacy_markers_are_not_reclaimed():
    client = FakeGitCodeClient(
        [_issue(121, UPGRADE_TITLE, UPGRADE_BODY)],
        comments={
            121: [
                {
                    "id": 1,
                    "author": {"username": "bot"},
                    "body": "该升级请求已接纳，自动升级流水线已经触发。\n\n<!-- oe-autopilot:accepted -->",
                }
            ]
        },
    )
    service, dispatch_calls = _service(client)
    summary = service.run(max_issues=3)
    assert dispatch_calls == []
    assert summary["skipped"][0]["reason"] == "legacy comment marker present"


def test_duplicate_request_is_linked_not_dispatched_twice():
    client = FakeGitCodeClient(
        [
            _issue(130, UPGRADE_TITLE, UPGRADE_BODY),
            _issue(131, UPGRADE_TITLE, UPGRADE_BODY),
        ]
    )
    service, dispatch_calls = _service(client)
    summary = service.run(max_issues=5)
    assert len(dispatch_calls) == 1
    assert summary["duplicates"][0]["issue_number"] == 131
    assert "检测到重复需求" in client.created_comments[-1]["body"]


def test_fallback_need_info_then_rerun_after_edit():
    result = {
        "request": RecognizedRequest(
            intent="upgrade_app",
            target=RequestTarget(app="istio"),
            confidence=0.9,
            missing_fields=("version", "os_version"),
            source="agent",
        )
    }

    def fallback(envelope):
        return result["request"]

    client = FakeGitCodeClient(
        [_issue(140, "帮我把 istio 升级一下", "", author="alice")]
    )
    store = InMemoryClaimStore()
    service, dispatch_calls = _service(client, store=store, fallback=fallback)
    first = service.run(max_issues=3)
    assert dispatch_calls == []
    claim = store.list_all()[0].record
    assert claim.state == "need-info"
    assert first["need_info"][0]["issue_number"] == 140

    result["request"] = RecognizedRequest(
        intent="upgrade_app",
        target=RequestTarget(
            app="istio",
            version="1.32.2",
            os_version="24.03-lts-sp4",
            source_url="https://github.com/istio/istio",
        ),
        confidence=0.95,
        source="agent",
    )
    second = service.run(max_issues=3)
    assert second["pending_approval"][0]["issue_number"] == 140
    assert store.list_all()[0].record.state == "pending_approval"


def test_pending_approval_comment_is_refreshed_when_render_format_changes():
    client = FakeGitCodeClient(
        [_issue(160, UPGRADE_TITLE, UPGRADE_BODY, author="alice")]
    )
    store = InMemoryClaimStore()
    service, dispatch_calls = _service(client, store=store)
    service.run(max_issues=3)
    assert dispatch_calls == []
    claim = store.list_all()[0].record
    assert claim.state == "pending_approval"
    old_request_id = claim.request_id
    # Simulate an old pending comment rendered by the previous code.
    client.comments[160][0]["body"] = (
        "## 自动处理待维护者确认\n\n"
        "- **Executor**：`upgrade_upstream_versions.yml`\n"
        "- **Scope**：`docker`\n"
        "- **识别假设**：old assumption\n"
        "- **识别方式**：Agent（confidence=0.90）\n"
        "- **Claim Agent 提示**：old message\n\n"
        f"<!-- oe-autopilot:request:{old_request_id} -->\n"
        "<!-- oe-autopilot:pending-approval -->"
    )
    created_before = len(client.created_comments)

    summary = service.run(max_issues=3)
    assert summary["skipped"][0]["reason"] == "awaiting approval"
    updates = [
        call for name, call in client.calls if name == "update_issue_comment"
    ]
    assert len(updates) == 1
    updated = updates[0]["body"]
    assert (
        "- **已受理**：将 grpc 镜像基于openEuler 24.03-LTS-SP4升级到 1.85.4"
        in updated
    )
    assert "Executor" not in updated
    assert "Scope" not in updated
    assert "Claim Agent 提示" not in updated
    assert len(client.created_comments) == created_before


def test_issue_intake_cli_command_is_registered():
    from scripts.harness import flow

    args = flow._parser().parse_args(
        [
            "issue-intake",
            "--target-repo",
            "openeuler/openeuler-docker-images",
            "--github-repository",
            "cosdt/openeuler-docker-autopilot",
            "--github-ref",
            "main",
            "--max-issues",
            "3",
        ]
    )
    assert args.handler is flow._issue_intake
    assert args.state_branch == "autopilot-state"
    assert args.max_issues == 3


def test_open_linked_pr_prevents_duplicate_dispatch():
    client = FakeGitCodeClient([_issue(150, UPGRADE_TITLE, UPGRADE_BODY)])
    client.pulls[150] = [
        {"state": "open", "url": "https://gitcode.com/.../merge_requests/1"}
    ]
    service, dispatch_calls = _service(client)
    summary = service.run(max_issues=3)
    assert dispatch_calls == []
    assert summary["duplicates"][0]["issue_number"] == 150
