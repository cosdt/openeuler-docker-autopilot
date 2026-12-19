import pytest


TARGET_REPO = "openeuler/openeuler-docker-images"
BRANCH = "auto/new-image/kvrocks/2.16.0-oe2403sp4"


class RecordingTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, request):
        self.requests.append(request)
        return self.responses.pop(0)


def _delivery_config(environment="test"):
    from scripts.lib.gitcode_client import DeliveryConfig

    if environment == "test":
        return DeliveryConfig.from_mapping(
            {
                "environment": "test",
                "delivery_mode": "fork_pr",
                "target_repo": TARGET_REPO,
                "push_repo": "m0_46560176/openeuler-docker-images",
                "target_branch": "master",
            }
        )
    return DeliveryConfig.from_mapping(
        {
            "environment": "production",
            "delivery_mode": "direct_branch_pr",
            "target_repo": TARGET_REPO,
            "push_repo": TARGET_REPO,
            "target_branch": "master",
        }
    )


def test_test_delivery_creates_cross_repo_pr_without_duplicate_lookup():
    from scripts.utils.gitcode import GitCodeClient, GitCodeResponse

    transport = RecordingTransport(
        [
            GitCodeResponse(
                status=201,
                payload={
                    "number": 42,
                    "html_url": "https://gitcode.com/openeuler/openeuler-docker-images/pull/42",
                },
            ),
            GitCodeResponse(
                status=200,
                payload=[{"number": "72", "title": "source issue"}],
            ),
            GitCodeResponse(
                status=200,
                payload=[{"number": "72", "title": "source issue"}],
            ),
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)
    config = _delivery_config()

    result = client.create_pull_request(
        config=config,
        title="[New Image] Add Apache Kvrocks 2.16.0",
        body="Validated on x86_64 and aarch64.",
        branch=BRANCH,
        issue_number=72,
    )

    assert result.number == 42
    assert result.url.endswith("/pull/42")
    assert len(transport.requests) == 3
    create, link, verify = transport.requests
    assert create.method == "POST"
    assert create.path == "/repos/openeuler/openeuler-docker-images/pulls"
    assert create.params == {"access_token": "top-secret"}
    assert create.json_body == {
        "title": "[New Image] Add Apache Kvrocks 2.16.0",
        "head": f"m0_46560176:{BRANCH}",
        "base": "master",
        "body": "Validated on x86_64 and aarch64.",
        "close_related_issue": True,
    }
    assert link.method == "POST"
    assert link.path == (
        "/repos/openeuler/openeuler-docker-images/pulls/42/issues"
    )
    assert link.params == {"access_token": "top-secret"}
    assert link.json_body == [72]
    assert verify.method == "GET"
    assert verify.path == link.path
    assert verify.params == {"access_token": "top-secret"}
    assert verify.json_body is None


def test_pr_creation_rejects_a_missing_linked_issue_after_verification():
    from scripts.utils.gitcode import (
        GitCodeAPIError,
        GitCodeClient,
        GitCodeResponse,
    )

    transport = RecordingTransport(
        [
            GitCodeResponse(
                status=201,
                payload={
                    "number": 42,
                    "html_url": "https://gitcode.com/example/pull/42",
                },
            ),
            GitCodeResponse(status=200, payload=[]),
            GitCodeResponse(status=200, payload=[]),
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    with pytest.raises(GitCodeAPIError, match="Issue #72.*not linked"):
        client.create_pull_request(
            config=_delivery_config(),
            title="[New Image] Add Apache Kvrocks 2.16.0",
            body="Validated on x86_64 and aarch64.",
            branch=BRANCH,
            issue_number=72,
        )


def test_production_delivery_checks_every_pr_page_before_rejecting_duplicate():
    from scripts.utils.gitcode import (
        DuplicatePullRequestError,
        GitCodeClient,
        GitCodeResponse,
    )

    title = "[New Image] Add Apache Kvrocks 2.16.0"
    first_page = [{"title": f"other-{index}"} for index in range(100)]
    transport = RecordingTransport(
        [
            GitCodeResponse(status=200, payload=first_page),
            GitCodeResponse(
                status=200,
                payload=[
                    {
                        "title": title,
                        "iid": 73,
                        "web_url": (
                            "https://gitcode.com/openeuler/"
                            "openeuler-docker-images/pull/73"
                        ),
                    }
                ],
            ),
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    with pytest.raises(DuplicatePullRequestError, match="73"):
        client.create_pull_request(
            config=_delivery_config("production"),
            title=title,
            body="body",
            branch=BRANCH,
        )

    assert [request.method for request in transport.requests] == ["GET", "GET"]
    assert transport.requests[0].params["page"] == 1
    assert transport.requests[1].params["page"] == 2


def test_create_issue_uses_official_owner_endpoint_and_repo_body_field():
    from scripts.utils.gitcode import GitCodeClient, GitCodeResponse

    transport = RecordingTransport(
        [
            GitCodeResponse(
                status=201,
                payload={
                    "iid": 9,
                    "web_url": (
                        "https://gitcode.com/openeuler/"
                        "openeuler-docker-images/issues/9"
                    ),
                },
            )
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    result = client.create_issue(
        target_repo=TARGET_REPO,
        title="[E2E TEST] controlled issue contract run-123",
        body="Create, update and close contract probe.",
        labels="e2e-test,automation",
    )

    assert result.number == 9
    assert result.url.endswith("/issues/9")
    request = transport.requests[0]
    assert request.method == "POST"
    assert request.path == "/repos/openeuler/issues"
    assert request.params == {"access_token": "top-secret"}
    assert request.json_body == {
        "repo": "openeuler-docker-images",
        "title": "[E2E TEST] controlled issue contract run-123",
        "body": "Create, update and close contract probe.",
        "labels": "e2e-test,automation",
    }


def test_response_aliases_are_normalized():
    from scripts.utils.gitcode import GitCodeClient, GitCodeResponse

    transport = RecordingTransport(
        [
            GitCodeResponse(
                status=201,
                payload={"iid": 7, "url": "https://gitcode.com/example/7"},
            )
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    result = client.create_issue(
        target_repo=TARGET_REPO,
        title="failure",
        body="body",
    )

    assert result.number == 7
    assert result.url == "https://gitcode.com/example/7"


def test_api_error_and_request_repr_redact_access_token():
    from scripts.utils.gitcode import (
        GitCodeAPIError,
        GitCodeClient,
        GitCodeRequest,
        GitCodeResponse,
    )

    token = "token-must-never-appear"
    request = GitCodeRequest(
        method="GET",
        path="/repos/openeuler/openeuler-docker-images/pulls",
        params={"access_token": token, "state": "open"},
    )
    assert token not in repr(request)
    assert "REDACTED" in repr(request)

    transport = RecordingTransport(
        [
            GitCodeResponse(
                status=401,
                payload={"message": f"invalid access token {token}"},
            )
        ]
    )
    client = GitCodeClient(token=token, transport=transport)

    with pytest.raises(GitCodeAPIError) as error:
        client.create_issue(
            target_repo=TARGET_REPO,
            title="failure",
            body="body",
        )

    assert token not in str(error.value)
    assert "REDACTED" in str(error.value)


def test_validate_only_cannot_create_pr_even_with_a_client():
    from scripts.lib.gitcode_client import DeliveryConfig
    from scripts.utils.gitcode import GitCodeClient, GitCodeWriteForbiddenError

    config = DeliveryConfig.from_mapping(
        {
            "environment": "test",
            "delivery_mode": "validate_only",
            "target_repo": TARGET_REPO,
            "push_repo": "m0_46560176/openeuler-docker-images",
            "target_branch": "master",
        }
    )
    transport = RecordingTransport([])
    client = GitCodeClient(token="top-secret", transport=transport)

    with pytest.raises(GitCodeWriteForbiddenError):
        client.create_pull_request(
            config=config,
            title="must not be created",
            body="body",
            branch=BRANCH,
        )

    assert transport.requests == []


def test_list_issue_pull_requests_reads_the_linked_pulls_endpoint():
    from scripts.utils.gitcode import GitCodeClient, GitCodeResponse

    transport = RecordingTransport(
        [
            GitCodeResponse(
                status=200,
                payload=[
                    {
                        "number": 6755,
                        "html_url": (
                            "https://gitcode.com/openeuler/"
                            "openeuler-docker-images/merge_requests/6755"
                        ),
                        "state": "open",
                        "merged_at": None,
                    },
                    {
                        "number": 6756,
                        "html_url": (
                            "https://gitcode.com/openeuler/"
                            "openeuler-docker-images/merge_requests/6756"
                        ),
                        "state": "merged",
                        "merged_at": "2026-05-07T15:05:42.745+08:00",
                    },
                ],
            )
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    pulls = client.list_issue_pull_requests(
        target_repo=TARGET_REPO, number=64
    )

    assert [
        (pull["number"], pull["state"], pull["merged"]) for pull in pulls
    ] == [(6755, "open", False), (6756, "merged", True)]
    request = transport.requests[0]
    assert request.method == "GET"
    assert request.path == (
        "/repos/openeuler/openeuler-docker-images/issues/64/pull_requests"
    )


def test_list_issue_pull_requests_rejects_a_non_array_response():
    from scripts.lib.gitcode_client import GitCodeAPIError
    from scripts.utils.gitcode import GitCodeClient, GitCodeResponse

    transport = RecordingTransport(
        [GitCodeResponse(status=200, payload={"message": "ok"})]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    with pytest.raises(GitCodeAPIError, match="must be an array"):
        client.list_issue_pull_requests(target_repo=TARGET_REPO, number=64)


def test_pr_creation_can_keep_many_linked_issues_open():
    """聚合多个 PR 的跟踪 Issue 不随单个 PR 合入关闭。"""
    from scripts.utils.gitcode import GitCodeClient, GitCodeResponse

    transport = RecordingTransport(
        [
            GitCodeResponse(
                status=201,
                payload={
                    "number": 42,
                    "html_url": "https://gitcode.com/example/pull/42",
                },
            ),
            GitCodeResponse(status=200, payload=[{"number": "72"}]),
            GitCodeResponse(status=200, payload=[{"number": "72"}]),
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    client.create_pull_request(
        config=_delivery_config(),
        title="[New Image] Add Apache Kvrocks 2.16.0",
        body="Validated on x86_64 and aarch64.",
        branch=BRANCH,
        issue_number=72,
        close_related_issue=False,
    )

    assert transport.requests[0].json_body["close_related_issue"] is False


def test_list_issues_preserves_arrays_and_paginates():
    from scripts.utils.gitcode import GitCodeClient, GitCodeResponse

    first_page = [
        {
            "number": index,
            "title": f"issue-{index}",
            "html_url": f"https://gitcode.com/example/issues/{index}",
        }
        for index in range(100)
    ]
    transport = RecordingTransport(
        [
            GitCodeResponse(status=200, payload=first_page),
            GitCodeResponse(
                status=200,
                payload=[
                    {
                        "number": 101,
                        "title": "matching issue",
                        "html_url": "https://gitcode.com/example/issues/101",
                    }
                ],
            ),
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    issues = client.list_issues(
        target_repo=TARGET_REPO,
        state="open",
        search="new-image-database-kvrocks",
    )

    assert len(issues) == 101
    assert issues[-1]["title"] == "matching issue"
    assert transport.requests[0].path == (
        "/repos/openeuler/openeuler-docker-images/issues"
    )
    assert transport.requests[0].params["page"] == 1
    assert transport.requests[0].params["filter"] == "all"
    assert transport.requests[1].params["page"] == 2
    assert transport.requests[1].params["search"] == (
        "new-image-database-kvrocks"
    )


def test_update_and_close_issue_use_official_owner_endpoint():
    from scripts.utils.gitcode import GitCodeClient, GitCodeResponse

    transport = RecordingTransport(
        [
            GitCodeResponse(
                status=200,
                payload={
                    "number": 9,
                    "html_url": (
                        "https://gitcode.com/openeuler/"
                        "openeuler-docker-images/issues/9"
                    ),
                },
            )
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    result = client.update_issue(
        target_repo=TARGET_REPO,
        number=9,
        title="[E2E TEST] updated contract run-123",
        body="Update succeeded; closing the controlled probe.",
        state="closed",
    )

    assert result.number == 9
    request = transport.requests[0]
    assert request.method == "PATCH"
    assert request.path == "/repos/openeuler/issues/9"
    assert request.json_body == {
        "repo": "openeuler-docker-images",
        "title": "[E2E TEST] updated contract run-123",
        "body": "Update succeeded; closing the controlled probe.",
        "state": "close",
    }


def test_get_issue_and_update_its_workflow_status():
    from scripts.utils.gitcode import GitCodeClient, GitCodeResponse

    issue = {
        "number": 64,
        "title": "【new-image】add kvrocks",
        "body": "request",
        "state": "open",
        "issue_state": "新建",
    }
    transport = RecordingTransport(
        [
            GitCodeResponse(status=200, payload=issue),
            GitCodeResponse(status=200, payload={**issue, "issue_state": "已接纳"}),
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    assert client.get_issue(target_repo=TARGET_REPO, number=64) == issue
    client.update_issue(
        target_repo=TARGET_REPO,
        number=64,
        title=issue["title"],
        body=issue["body"],
        state="open",
        issue_status="已接纳",
    )

    get_request, update_request = transport.requests
    assert get_request.method == "GET"
    assert get_request.path == (
        "/repos/openeuler/openeuler-docker-images/issues/64"
    )
    assert update_request.json_body == {
        "repo": "openeuler-docker-images",
        "title": "【new-image】add kvrocks",
        "body": "request",
        "state": "reopen",
        "status": "已接纳",
    }


def test_get_retries_transient_failures_but_post_does_not():
    from scripts.utils.gitcode import GitCodeAPIError, GitCodeClient, GitCodeResponse

    sleeps = []
    get_transport = RecordingTransport(
        [
            GitCodeResponse(status=429, payload={"message": "slow down"}),
            GitCodeResponse(status=503, payload={"message": "unavailable"}),
            GitCodeResponse(status=200, payload=[]),
        ]
    )
    client = GitCodeClient(
        token="top-secret",
        transport=get_transport,
        sleep=sleeps.append,
    )

    assert client.list_issues(target_repo=TARGET_REPO) == []
    assert len(get_transport.requests) == 3
    assert sleeps == [1, 2]

    post_transport = RecordingTransport(
        [GitCodeResponse(status=503, payload={"message": "ambiguous write"})]
    )
    client = GitCodeClient(
        token="top-secret",
        transport=post_transport,
        sleep=lambda _: None,
    )

    with pytest.raises(GitCodeAPIError, match="ambiguous write"):
        client.create_issue(
            target_repo=TARGET_REPO,
            title="do not retry",
            body="body",
        )

    assert len(post_transport.requests) == 1


def test_create_issue_comment_uses_repository_issue_endpoint():
    from scripts.utils.gitcode import GitCodeClient, GitCodeResponse

    transport = RecordingTransport(
        [
            GitCodeResponse(
                status=201,
                payload={"id": 88, "body": "contract update"},
            )
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    result = client.create_issue_comment(
        target_repo=TARGET_REPO,
        number=9,
        body="contract update",
    )

    assert result == {"id": 88, "body": "contract update"}
    request = transport.requests[0]
    assert request.method == "POST"
    assert request.path == (
        "/repos/openeuler/openeuler-docker-images/issues/9/comments"
    )
    assert request.json_body == {"body": "contract update"}


def test_list_issue_comments_paginates_all_comments():
    from scripts.utils.gitcode import GitCodeClient, GitCodeResponse

    first = [{"id": index, "body": f"comment-{index}"} for index in range(100)]
    transport = RecordingTransport(
        [
            GitCodeResponse(status=200, payload=first),
            GitCodeResponse(status=200, payload=[{"id": 101, "body": "last"}]),
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    comments = client.list_issue_comments(target_repo=TARGET_REPO, number=9)

    assert len(comments) == 101
    assert [request.params["page"] for request in transport.requests] == [1, 2]


def test_list_pull_requests_normalizes_head_body_and_merged_fields():
    from scripts.utils.gitcode import GitCodeClient, GitCodeResponse

    transport = RecordingTransport(
        [
            GitCodeResponse(
                status=200,
                payload=[
                    {
                        "number": 7,
                        "html_url": "https://gitcode.example/pulls/7",
                        "title": "upgrade",
                        "body": "marker",
                        "head": {"ref": "auto/oe-upgrade/redis"},
                        "base": {"ref": "master"},
                        "state": "closed",
                        "merged_at": "2026-08-01T00:00:00Z",
                    }
                ],
            )
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    pulls = client.list_pull_requests(target_repo=TARGET_REPO, state="all")

    assert pulls[0] == {
        "number": 7,
        "url": "https://gitcode.example/pulls/7",
        "title": "upgrade",
        "body": "marker",
        "head": "auto/oe-upgrade/redis",
        "base": "master",
        "state": "closed",
        "merged": True,
    }


def test_production_duplicate_guard_prefers_exact_head_branch():
    from scripts.utils.gitcode import (
        DuplicatePullRequestError,
        GitCodeClient,
        GitCodeResponse,
    )

    transport = RecordingTransport(
        [
            GitCodeResponse(
                status=200,
                payload=[
                    {
                        "number": 7,
                        "html_url": "https://gitcode.example/pulls/7",
                        "title": "old wording",
                        "body": "marker",
                        "head": {"ref": BRANCH},
                        "base": {"ref": "master"},
                        "state": "open",
                    }
                ],
            )
        ]
    )
    client = GitCodeClient(token="top-secret", transport=transport)

    with pytest.raises(DuplicatePullRequestError, match="#7"):
        client.create_pull_request(
            config=_delivery_config("production"),
            title="new wording",
            body="body",
            branch=BRANCH,
        )


def test_legacy_gitcode_cli_uses_the_shared_safe_client(monkeypatch):
    from scripts.utils import gitcode

    calls = []

    class SharedClient:
        def __init__(self, **kwargs):
            calls.append(("init", kwargs))

        def _request(self, method, path, **kwargs):
            calls.append(("request", method, path, kwargs))
            return {"ok": True}

    monkeypatch.setenv("GITCODE_TOKEN", "secret")
    monkeypatch.setattr(gitcode, "GitCodeClient", SharedClient)

    result = gitcode._api_request(
        "GET",
        "/repos/openeuler/images/pulls?state=open&page=2",
    )

    assert result == {"ok": True}
    assert calls == [
        ("init", {"token": "secret", "issue_token": "secret"}),
        (
            "request",
            "GET",
            "/repos/openeuler/images/pulls",
            {"params": {"state": "open", "page": "2"}, "json_body": None},
        ),
    ]


def test_issue_management_uses_the_issue_token_and_comments_prs_use_the_bot():
    from scripts.lib.gitcode_client import GitCodeClient, GitCodeResponse

    transport = RecordingTransport(
        [
            GitCodeResponse(status=200, payload=[]),
            GitCodeResponse(status=200, payload=[]),
            GitCodeResponse(status=201, payload={"id": 1}),
            GitCodeResponse(status=200, payload={"number": 7, "title": "t"}),
            GitCodeResponse(status=200, payload={"number": 7, "title": "t"}),
            GitCodeResponse(status=201, payload={"number": 9, "title": "new"}),
            GitCodeResponse(status=200, payload=[]),
            GitCodeResponse(status=200, payload=[{"number": 7, "title": "t"}]),
        ]
    )
    client = GitCodeClient(
        token="bot-token",
        issue_token="issue-token",
        transport=transport,
    )

    client.list_issues(target_repo=TARGET_REPO, state="open")
    client.list_pull_requests(target_repo=TARGET_REPO, state="open")
    client.create_issue_comment(target_repo=TARGET_REPO, number=7, body="hi")
    client.get_issue(target_repo=TARGET_REPO, number=7)
    client.update_issue(
        target_repo=TARGET_REPO,
        number=7,
        title="t",
        body="b",
        state="open",
    )
    client.create_issue(target_repo=TARGET_REPO, title="t", body="b")
    client.link_pull_request_issue(
        target_repo=TARGET_REPO, pull_number=7, issue_number=7
    )

    methods = [request.method for request in transport.requests]
    tokens = [request.params["access_token"] for request in transport.requests]
    assert methods == [
        "GET",
        "GET",
        "POST",
        "GET",
        "PATCH",
        "POST",
        "POST",
        "GET",
    ]
    # 读 Issue、改状态/标题、新建 Issue 走 issue token；
    # 发评论、PR 读取/关联仍走 bot token。
    assert tokens == [
        "issue-token",
        "bot-token",
        "bot-token",
        "issue-token",
        "issue-token",
        "issue-token",
        "bot-token",
        "bot-token",
    ]


def test_update_issue_comment_uses_bot_token_and_patch_endpoint():
    from scripts.lib.gitcode_client import GitCodeClient, GitCodeResponse

    transport = RecordingTransport(
        [
            GitCodeResponse(
                status=200,
                payload={"id": 12, "body": "new text"},
            )
        ]
    )
    client = GitCodeClient(
        token="bot-token",
        issue_token="issue-token",
        transport=transport,
    )

    result = client.update_issue_comment(
        target_repo=TARGET_REPO,
        comment_id=12,
        body="new text",
    )

    assert result == {"id": 12, "body": "new text"}
    request = transport.requests[0]
    assert request.method == "PATCH"
    assert request.path == (
        "/repos/openeuler/openeuler-docker-images/issues/comments/12"
    )
    assert request.params == {"access_token": "bot-token"}
    assert request.json_body == {"body": "new text"}


def test_list_issue_comments_is_throttled_between_requests():
    from scripts.lib.gitcode_client import GitCodeClient, GitCodeResponse

    now = [0.0]
    sleeps: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)
        now[0] += seconds

    transport = RecordingTransport(
        [
            GitCodeResponse(status=200, payload=[]),
            GitCodeResponse(status=200, payload=[]),
            GitCodeResponse(status=200, payload=[]),
        ]
    )
    client = GitCodeClient(
        token="token",
        transport=transport,
        sleep=fake_sleep,
        clock=lambda: now[0],
        comment_interval=1.5,
    )

    client.list_issue_comments(target_repo=TARGET_REPO, number=1)
    now[0] += 0.5
    client.list_issue_comments(target_repo=TARGET_REPO, number=2)
    now[0] += 2.0
    client.list_issue_comments(target_repo=TARGET_REPO, number=3)

    assert sleeps == [1.0]


def test_missing_issue_token_falls_back_to_the_bot_token():
    from scripts.lib.gitcode_client import GitCodeClient, GitCodeResponse

    transport = RecordingTransport([GitCodeResponse(status=200, payload=[])])
    client = GitCodeClient(token="only-token", transport=transport)

    client.list_issues(target_repo=TARGET_REPO, state="open")

    assert transport.requests[0].params["access_token"] == "only-token"
