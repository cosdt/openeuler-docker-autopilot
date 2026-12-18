import base64
import json

import pytest

from scripts.lib.intake.approval import (
    ApprovalConfig,
    find_approval_decision,
    parse_approval_commands,
)
from scripts.lib.intake.claim_store import (
    ClaimAlreadyExistsError,
    ClaimConflictError,
    GitHubContentsClaimStore,
    GitHubRequest,
    GitHubResponse,
    InMemoryClaimStore,
)
from scripts.lib.intake.models import ClaimRecord, IssueComment, claim_id_for


def _record(claim_id="claim-1", issue_number=1, state="pending_approval"):
    return ClaimRecord(
        claim_id=claim_id,
        issue_number=issue_number,
        dedupe_key="upgrade:x:1.0",
        state=state,
        scenario="version-update",
        executor_workflow="upgrade_upstream_versions.yml",
        dispatch_inputs={"app": "x", "version": "1.0"},
        request_id="req-abcdef0123456789",
        created_at="2026-12-18T00:00:00Z",
        updated_at="2026-12-18T00:00:00Z",
        history=({"state": state, "at": "2026-12-18T00:00:00Z"},),
    )


class FakeGitHubTransport:
    def __init__(self, branch="autopilot-state"):
        self.branch = branch
        self.branch_exists = False
        self.files = {}
        self.sha_counter = 0
        self.requests = []

    def _next_sha(self):
        self.sha_counter += 1
        return f"sha-{self.sha_counter}"

    def __call__(self, request: GitHubRequest) -> GitHubResponse:
        self.requests.append(request)
        path = request.path
        if request.method == "GET" and path.endswith(f"/branches/{self.branch}"):
            if self.branch_exists:
                return GitHubResponse(200, {"name": self.branch})
            return GitHubResponse(404, {"message": "Not Found"})
        if request.method == "POST" and path.endswith("/git/trees"):
            return GitHubResponse(201, {"sha": "tree-sha"})
        if request.method == "POST" and path.endswith("/git/commits"):
            return GitHubResponse(201, {"sha": "commit-sha"})
        if request.method == "POST" and path.endswith("/git/refs"):
            self.branch_exists = True
            return GitHubResponse(201, {"ref": f"refs/heads/{self.branch}"})
        if request.method == "GET" and path.endswith("/contents/claims"):
            if not self.branch_exists:
                return GitHubResponse(404, {"message": "Not Found"})
            return GitHubResponse(
                200,
                [
                    {"name": f"{claim_id}.json", "type": "file"}
                    for claim_id in sorted(self.files)
                ],
            )
        if "/contents/claims/" in path:
            claim_id = path.rsplit("/claims/", 1)[1].split(".json", 1)[0]
            if request.method == "GET":
                if claim_id not in self.files:
                    return GitHubResponse(404, {"message": "Not Found"})
                content, sha = self.files[claim_id]
                return GitHubResponse(
                    200,
                    {
                        "content": base64.b64encode(content.encode()).decode(),
                        "sha": sha,
                        "path": f"claims/{claim_id}.json",
                    },
                )
            if request.method == "PUT":
                body = request.json_body
                existing = self.files.get(claim_id)
                if "sha" in body:
                    if existing is None or existing[1] != body["sha"]:
                        return GitHubResponse(409, {"message": "sha mismatch"})
                elif existing is not None:
                    return GitHubResponse(422, {"message": "already exists"})
                content = base64.b64decode(body["content"]).decode()
                new_sha = self._next_sha()
                self.files[claim_id] = (content, new_sha)
                return GitHubResponse(
                    200 if existing else 201,
                    {"content": {"sha": new_sha, "path": f"claims/{claim_id}.json"}},
                )
        raise AssertionError(f"unexpected request: {request}")


def test_github_store_creates_orphan_branch_and_roundtrips_claims():
    transport = FakeGitHubTransport()
    store = GitHubContentsClaimStore(
        token="secret",
        repository="cosdt/openeuler-docker-autopilot",
        transport=transport,
        sleep=lambda _: None,
    )
    record = _record()
    stored = store.create(record)
    assert transport.branch_exists
    assert stored.sha
    assert store.get("claim-1").record.to_dict() == record.to_dict()

    updated = record.with_state(
        "approved",
        now="2026-12-18T00:01:00Z",
        approved_by="maintainer",
    )
    saved = store.update(updated, stored.sha)
    assert saved.record.state == "approved"
    assert store.get("claim-1").record.approved_by == "maintainer"

    with pytest.raises(ClaimAlreadyExistsError):
        store.create(record)
    with pytest.raises(ClaimConflictError):
        store.update(updated, stored.sha)

    all_claims = store.list_all()
    assert [item.record.claim_id for item in all_claims] == ["claim-1"]


def test_memory_store_implements_cas_contract():
    store = InMemoryClaimStore()
    record = _record("claim-2", 2)
    stored = store.create(record)
    assert store.get("claim-2") is not None
    with pytest.raises(ClaimAlreadyExistsError):
        store.create(record)
    with pytest.raises(ClaimConflictError):
        store.update(record, "wrong")
    assert len(store.list_all()) == 1


def test_approval_config_and_commands():
    config = ApprovalConfig.load()
    assert config.is_whitelisted("openeuler-upgrade-bot")
    assert config.is_whitelisted("someone", author_role="maintainer")
    assert config.is_approver("duguhaotian")
    assert config.is_approver("alice", author_role="owner")
    assert not config.is_approver("random-user")
    assert not config.is_whitelisted("random-user")

    comments = [
        IssueComment(
            id=1,
            author="alice",
            body="/autopilot approve req-aaaaaaaaaaaaaaaa",
            created_at="2026-12-18T00:00:00Z",
        ),
        IssueComment(
            id=2,
            author="random-user",
            body="/autopilot approve req-aaaaaaaaaaaaaaaa",
            created_at="2026-12-18T00:01:00Z",
        ),
        IssueComment(
            id=3,
            author="duguhaotian",
            body="/autopilot approve req-bbbbbbbbbbbbbbbb",
            created_at="2026-12-18T00:02:00Z",
        ),
    ]
    commands = parse_approval_commands(comments)
    assert [command.action for command in commands] == ["approve"] * 3
    assert commands[2].request_id == "req-bbbbbbbbbbbbbbbb"

    # Non-approver and author self-approval are ignored.
    assert (
        find_approval_decision(
            comments[:1],
            request_id="req-aaaaaaaaaaaaaaaa",
            config=config,
            issue_author="alice",
        )
        is None
    )
    assert (
        find_approval_decision(
            comments[1:2],
            request_id="req-aaaaaaaaaaaaaaaa",
            config=config,
        )
        is None
    )
    decision = find_approval_decision(
        comments[2:],
        request_id="req-bbbbbbbbbbbbbbbb",
        config=config,
    )
    assert decision is not None
    assert decision.author == "duguhaotian"


def test_custom_approval_config_files(tmp_path):
    whitelist = tmp_path / "whitelist.yml"
    approvers = tmp_path / "approvers.yml"
    whitelist.write_text("whitelist:\n  - trusted-bot\n", encoding="utf-8")
    approvers.write_text("approvers:\n  - \"@Maintainer\"\n", encoding="utf-8")
    config = ApprovalConfig.load(
        whitelist_file=whitelist, approvers_file=approvers
    )
    assert config.is_whitelisted("trusted-bot")
    assert not config.is_whitelisted("openeuler-upgrade-bot")
    assert config.is_approver("maintainer")
    assert find_approval_decision(
        [
            IssueComment(
                id=9,
                author="maintainer",
                body="please check\n/autopilot approve req-1234\nthanks",
            )
        ],
        request_id="req-1234",
        config=config,
    ) is not None
