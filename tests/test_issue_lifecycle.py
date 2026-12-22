import json
from dataclasses import dataclass

import pytest


TARGET_REPO = "openeuler/openeuler-docker-images"
GITHUB_RUN_URL = (
    "https://github.com/cosdt/openeuler-docker-autopilot/"
    "actions/runs/123456"
)


def _task():
    from scripts.lib.task_spec import TaskSpec

    return TaskSpec.from_workflow_dispatch(
        {
            "app": "kvrocks",
            "version": "2.16.0",
            "os_version": "24.03-lts-sp4",
            "domain": "Database",
            "source_url": "https://github.com/apache/kvrocks/tree/v2.16.0",
        }
    )


@dataclass(frozen=True)
class Resource:
    number: int
    url: str


class StatefulIssueClient:
    def __init__(self, existing=None):
        self.issue = existing
        self.calls = []

    def list_issues(self, **kwargs):
        self.calls.append(("list", kwargs))
        return [self.issue] if self.issue else []

    def create_issue(self, **kwargs):
        self.calls.append(("create", kwargs))
        self.issue = {
            "number": 19,
            "html_url": "https://gitcode.com/example/issues/19",
            "title": kwargs["title"],
            "body": kwargs["body"],
            "state": "open",
        }
        return Resource(number=19, url=self.issue["html_url"])

    def update_issue(self, **kwargs):
        self.calls.append(("update", kwargs))
        self.issue = {
            "number": kwargs["number"],
            "html_url": "https://gitcode.com/example/issues/19",
            "title": kwargs["title"],
            "body": kwargs["body"],
            "state": kwargs["state"],
        }
        return Resource(number=kwargs["number"], url=self.issue["html_url"])

    def create_issue_comment(self, **kwargs):
        self.calls.append(("comment", kwargs))
        return {"id": 3, "body": kwargs["body"]}


def _report(*, attempts=3, terminal_delivery_error=False):
    from scripts.lib.issue_lifecycle import FailureIssueReport

    return FailureIssueReport(
        task=_task(),
        failure_stage="dual-arch-test",
        attempt_count=attempts,
        terminal_delivery_error=terminal_delivery_error,
        architecture_status={
            "x86_64": "passed",
            "aarch64": "failed: version assertion",
        },
        repair_summaries=(
            "round 1: corrected build dependency",
            "round 2: corrected ARM library path",
            "round 3: version assertion still fails",
        ),
        run_url="https://github.com/Meihan-chen/repo/actions/runs/123456",
        artifact_url="https://github.com/Meihan-chen/repo/actions/runs/123456",
        suggested_action="Inspect the aarch64 version output.",
    )


@pytest.mark.parametrize(
    ("successful", "attempts"),
    [(True, 3), (False, 1), (False, 2)],
)
def test_intermediate_failure_or_success_never_writes_issue(successful, attempts):
    from scripts.lib.issue_lifecycle import report_terminal_failure

    client = StatefulIssueClient()

    result = report_terminal_failure(
        client=client,
        target_repo=TARGET_REPO,
        report=_report(attempts=attempts),
        successful=successful,
    )

    assert result is None
    assert client.calls == []


def test_terminal_failure_creates_structured_needs_human_review_issue():
    from scripts.lib.issue_lifecycle import report_terminal_failure

    client = StatefulIssueClient()

    result = report_terminal_failure(
        client=client,
        target_repo=TARGET_REPO,
        report=_report(),
        successful=False,
    )

    assert result.number == 19
    assert [name for name, _ in client.calls] == ["list", "create"]
    list_call = client.calls[0][1]
    assert list_call == {
        "target_repo": TARGET_REPO,
        "state": "all",
        "search": _task().task_id,
    }
    create_call = client.calls[1][1]
    assert create_call["labels"] == "needs-human-review"
    assert not create_call["title"].startswith("[E2E TEST]")
    body = create_call["body"]
    assert f"<!-- oe-autopilot-task:{_task().task_id} -->" in body
    assert "## 自动处理已终止，需要人工处理" in body
    assert "## 任务信息" in body
    assert "`Database/kvrocks`" in body
    assert "kvrocks" in body
    assert "`2.16.0`" in body
    assert _task().to_json() not in body
    assert "双架构测试" in body
    assert "dual-arch-test" not in body
    assert "x86_64：通过" in body
    assert "aarch64：失败：version assertion" in body
    assert "round 3: version assertion still fails" in body
    assert "Inspect the aarch64 version output." in body


def test_terminal_delivery_error_can_report_before_third_repair_round():
    from scripts.lib.issue_lifecycle import report_terminal_failure

    client = StatefulIssueClient()

    result = report_terminal_failure(
        client=client,
        target_repo=TARGET_REPO,
        report=_report(attempts=1, terminal_delivery_error=True),
        successful=False,
    )

    assert result.number == 19
    assert [name for name, _ in client.calls] == ["list", "create"]


def test_existing_issue_with_exact_marker_is_updated_not_duplicated():
    from scripts.lib.issue_lifecycle import report_terminal_failure

    marker = f"<!-- oe-autopilot-task:{_task().task_id} -->"
    client = StatefulIssueClient(
        existing={
            "number": "27",
            "html_url": "https://gitcode.com/example/issues/27",
            "title": "old",
            "body": f"{marker}\nold failure",
            "state": "closed",
        }
    )

    result = report_terminal_failure(
        client=client,
        target_repo=TARGET_REPO,
        report=_report(),
        successful=False,
    )

    assert result.number == 27
    assert [name for name, _ in client.calls] == ["list", "update"]
    update_call = client.calls[1][1]
    assert update_call["number"] == 27
    assert update_call["state"] == "open"
    assert update_call["labels"] == "needs-human-review"


def test_controlled_probe_is_explicit_idempotent_commented_and_closed():
    from scripts.lib.issue_lifecycle import run_controlled_issue_probe

    client = StatefulIssueClient()

    result = run_controlled_issue_probe(
        client=client,
        target_repo=TARGET_REPO,
        task=_task(),
        environment="test",
        operation="failure_issue_contract_test",
        github_run_id="123456",
        github_run_url=GITHUB_RUN_URL,
        failure_stage="aarch64-build",
    )

    assert result.number == 19
    assert result.url.endswith("/issues/19")
    assert [name for name, _ in client.calls] == [
        "list",
        "create",
        "list",
        "update",
        "comment",
        "update",
    ]
    create_call = client.calls[1][1]
    assert create_call["title"].startswith("[E2E TEST]")
    assert "Kvrocks 2.16.0" in create_call["title"]
    assert "aarch64-build" in create_call["title"]
    assert "run 123456" in create_call["title"]
    assert "e2e-" in create_call["body"]
    assert GITHUB_RUN_URL in create_call["body"]
    assert "Meihan-chen/openeuler-docker-images-workflow" not in (
        create_call["body"]
    )
    assert client.calls[-1][1]["state"] == "closed"
    assert "closed automatically" in client.calls[-1][1]["body"]


def test_controlled_probe_never_creates_twice_when_new_issue_is_not_yet_listed():
    from scripts.lib.issue_lifecycle import (
        IssueLifecycleError,
        run_controlled_issue_probe,
    )

    class DelayedIndexClient(StatefulIssueClient):
        def list_issues(self, **kwargs):
            self.calls.append(("list", kwargs))
            return []

    client = DelayedIndexClient()

    with pytest.raises(IssueLifecycleError, match="not visible"):
        run_controlled_issue_probe(
            client=client,
            target_repo=TARGET_REPO,
            task=_task(),
            environment="test",
            operation="failure_issue_contract_test",
            github_run_id="123456",
            github_run_url=GITHUB_RUN_URL,
            failure_stage="aarch64-build",
        )

    assert [name for name, _ in client.calls] == [
        "list",
        "create",
        "list",
    ]


@pytest.mark.parametrize(
    ("environment", "operation"),
    [
        ("production", "failure_issue_contract_test"),
        ("test", "validate_only"),
        ("test", "fork_pr"),
    ],
)
def test_controlled_probe_rejects_non_explicit_or_non_test_invocation(
    environment, operation
):
    from scripts.lib.issue_lifecycle import (
        IssueOperationForbiddenError,
        run_controlled_issue_probe,
    )

    client = StatefulIssueClient()

    with pytest.raises(IssueOperationForbiddenError):
        run_controlled_issue_probe(
            client=client,
            target_repo=TARGET_REPO,
            task=_task(),
            environment=environment,
            operation=operation,
            github_run_id="123456",
            github_run_url=GITHUB_RUN_URL,
            failure_stage="aarch64-build",
        )

    assert client.calls == []


MINIMAL_ISSUE_TITLE = (
    "【自动升级需求】add kvrocks 2.16.0 docker image on "
    "openEuler 24.03-LTS-SP4"
)
MINIMAL_ISSUE_BODY = """**软件包名称（Package Name）：** kvrocks
**源码仓库（Source Repository）：** https://github.com/apache/kvrocks/tree/v2.16.0
**所属领域（Domain）：** 数据库
"""


class TriggerIssueClient:
    def __init__(self, issue):
        self.issue = dict(issue)
        self.calls = []
        self.pulls = []

    def get_issue(self, **kwargs):
        self.calls.append(("get", kwargs))
        return dict(self.issue)

    def list_issue_pull_requests(self, **kwargs):
        self.calls.append(("pulls", kwargs))
        return [dict(pull) for pull in self.pulls]

    def update_issue(self, **kwargs):
        self.calls.append(("update", kwargs))
        self.issue.update(
            {
                "title": kwargs["title"],
                "body": kwargs["body"],
                "state": kwargs["state"],
                "issue_state": kwargs.get("issue_status"),
                "issue_state_detail": {
                    "title": kwargs.get("issue_status"),
                },
            }
        )
        return Resource(
            number=kwargs["number"],
            url=f"https://gitcode.com/example/issues/{kwargs['number']}",
        )

    def create_issue_comment(self, **kwargs):
        self.calls.append(("comment", kwargs))
        return {"id": 3, "body": kwargs["body"]}


def _new_trigger_issue(**overrides):
    issue = {
        "number": 64,
        "html_url": "https://gitcode.com/example/issues/64",
        "title": MINIMAL_ISSUE_TITLE,
        "body": MINIMAL_ISSUE_BODY,
        "state": "open",
        "issue_state": "新建",
        "issue_state_detail": {"title": "新建"},
    }
    issue.update(overrides)
    return issue


@pytest.mark.parametrize(
    ("outcome", "pr_url", "expected_status", "expected_state"),
    [
        (
            "success",
            "https://gitcode.com/openeuler/openeuler-docker-images/pull/4000",
            "已接纳",
            "open",
        ),
        ("failure", "", "已接纳", "open"),
        ("needs-human-review", "", "已接纳", "open"),
    ],
)
def test_trigger_issue_is_finalized_from_scenario_one_result(
    outcome, pr_url, expected_status, expected_state
):
    from scripts.lib.issue_lifecycle import finalize_new_image_issue

    client = TriggerIssueClient(
        _new_trigger_issue(
            issue_state="已接纳",
            issue_state_detail={"title": "已接纳"},
        )
    )

    finalize_new_image_issue(
        client=client,
        target_repo=TARGET_REPO,
        issue_number=64,
        outcome=outcome,
        run_url="https://github.com/Meihan-chen/repo/actions/runs/123",
        pr_url=pr_url,
        failure_summary="package_candidate=failure",
    )

    assert [name for name, _ in client.calls] == ["get", "comment"]
    comment = client.calls[1][1]["body"]
    assert "actions/runs/123" in comment
    if outcome == "success":
        # 有关联 PR 时 Issue 保持打开，等 PR 合入后由 GitCode 自动关闭。
        assert pr_url in comment
        assert "Issue 保持打开" in comment
        assert "自动关闭" in comment
    else:
        assert "package_candidate=failure" in comment
        if outcome == "needs-human-review":
            assert "需要人工处理" in comment
    assert client.issue["issue_state"] == expected_status
    assert client.issue["state"] == expected_state


def test_failure_branch_hides_internal_pipeline_status_string(tmp_path):
    from scripts.lib.issue_lifecycle import finalize_new_image_issue

    client = TriggerIssueClient(
        _new_trigger_issue(
            issue_state="已接纳",
            issue_state_detail={"title": "已接纳"},
        )
    )

    finalize_new_image_issue(
        client=client,
        target_repo=TARGET_REPO,
        issue_number=64,
        outcome="failure",
        run_url="https://github.com/cosdt/openeuler-docker-autopilot/actions/runs/1",
        failure_summary=(
            "prepare=success, arm-replay=success, round-1=failure, "
            "round-2=skipped, round-3=skipped, round-4=skipped, "
            "terminal1=, terminal2=, terminal3=, terminal4=, "
            "package=skipped, delivery=skipped"
        ),
    )

    comment = client.calls[1][1]["body"]
    assert "流水线执行失败，请打开工作流运行日志查看失败原因。" in comment
    assert "prepare=success" not in comment
    assert "round-1=failure" not in comment


def test_needs_human_review_fallback_renders_readable_pipeline_status(tmp_path):
    """缺 needs-human 报告时，workflow 的机器状态串要转成可读说明，不再原样进证据。"""
    from scripts.lib.issue_lifecycle import finalize_new_image_issue

    client = TriggerIssueClient(
        _new_trigger_issue(
            issue_state="已接纳",
            issue_state_detail={"title": "已接纳"},
        )
    )

    finalize_new_image_issue(
        client=client,
        target_repo=TARGET_REPO,
        issue_number=64,
        outcome="needs-human-review",
        run_url="https://github.com/Meijian-chen/repo/actions/runs/123",
        failure_summary=(
            "prepare=failure, arm-replay=skipped, round-1=skipped, "
            "round-2=skipped, round-3=skipped, round-4=skipped, "
            "terminal1=, terminal2=, terminal3=, terminal4=, "
            "package=skipped, delivery=skipped"
        ),
        failure_evidence_dir=tmp_path,
    )

    comment = client.calls[1][1]["body"]
    assert "未获取到需要人工处理的阶段证据" in comment
    assert "准备 失败" in comment
    assert "失败阶段：`准备`" in comment
    assert "请打开本次工作流运行日志定位具体失败步骤。" in comment
    assert "prepare=failure" not in comment
    assert "round-1=skipped" not in comment


def test_pipeline_status_fallback_ignores_free_text_summaries():
    from scripts.lib.issue_lifecycle import _pipeline_status_fallback

    assert _pipeline_status_fallback("package_candidate=failure") is None
    assert _pipeline_status_fallback("arm64 replay rejected") is None
    assert _pipeline_status_fallback("") is None
    rendered = _pipeline_status_fallback(
        "prepare=success, arm-replay=failure, round-1=skipped, "
        "round-2=skipped, round-3=skipped, round-4=skipped, "
        "terminal1=, terminal2=, terminal3=, terminal4=, "
        "package=skipped, delivery=skipped"
    )
    assert rendered is not None
    assert "ARM 复现 失败" in rendered
    assert "失败阶段：`ARM 复现`" in rendered


def test_already_closed_issue_is_left_alone_after_pr_merge():
    """PR 合入把 Issue 关掉后，重复收口不应再改写状态或重复回帖。"""
    from scripts.lib.issue_lifecycle import finalize_new_image_issue

    client = TriggerIssueClient(
        _new_trigger_issue(
            issue_state="已完成",
            issue_state_detail={"title": "已完成"},
            state="closed",
        )
    )

    result = finalize_new_image_issue(
        client=client,
        target_repo=TARGET_REPO,
        issue_number=64,
        outcome="success",
        run_url=GITHUB_RUN_URL,
        pr_url=(
            "https://gitcode.com/openeuler/openeuler-docker-images/pull/4000"
        ),
    )

    assert result is None
    assert [name for name, _ in client.calls] == ["get"]


def test_successful_run_without_a_docker_pr_only_comments_the_issue():
    """没有 PR 时只回写评论，不修改或关闭 Issue 状态。"""
    from scripts.lib.issue_lifecycle import finalize_upgrade_issue

    client = TriggerIssueClient(
        _upgrade_trigger_issue(
            issue_state="已接纳",
            issue_state_detail={"title": "已接纳"},
        )
    )
    client.pulls = []

    finalize_upgrade_issue(
        client=client,
        target_repo=TARGET_REPO,
        issue_number=81,
        outcome="success",
        run_url=GITHUB_RUN_URL,
    )

    assert client.issue["state"] == "open"
    assert client.issue["issue_state"] == "已接纳"
    assert [name for name, _ in client.calls] == ["get", "pulls", "comment"]
    assert client.calls[2][1]["body"].startswith("## 自动升级流水线已完成")
    assert "结果已回写评论" not in client.calls[2][1]["body"]


def test_linked_open_docker_pr_keeps_a_pr_less_success_open():
    """PR 链接由 PR 自身的关联提供时，即使本轮没拿到 pr_url 也要保持打开。"""
    from scripts.lib.issue_lifecycle import finalize_upgrade_issue

    client = TriggerIssueClient(
        _upgrade_trigger_issue(
            issue_state="已接纳",
            issue_state_detail={"title": "已接纳"},
        )
    )
    client.pulls = [
        {
            "number": 6755,
            "url": (
                "https://gitcode.com/openeuler/openeuler-docker-images/"
                "merge_requests/6755"
            ),
            "state": "open",
            "merged": False,
        }
    ]

    finalize_upgrade_issue(
        client=client,
        target_repo=TARGET_REPO,
        issue_number=81,
        outcome="success",
        run_url=GITHUB_RUN_URL,
        summary="- conda 登记完成",
    )

    assert client.issue["state"] == "open"
    assert client.issue["issue_state"] == "已接纳"
    comment = client.calls[2][1]["body"]
    assert "merge_requests/6755" in comment
    assert "Issue 保持打开" in comment


def test_closed_docker_pr_does_not_close_the_issue():
    """已关闭未合入的 PR 不再代表待评审，但流水线也不修改/关闭 Issue 状态。"""
    from scripts.lib.issue_lifecycle import finalize_upgrade_issue

    client = TriggerIssueClient(
        _upgrade_trigger_issue(
            issue_state="已接纳",
            issue_state_detail={"title": "已接纳"},
        )
    )
    client.pulls = [
        {
            "number": 6755,
            "url": (
                "https://gitcode.com/openeuler/openeuler-docker-images/"
                "merge_requests/6755"
            ),
            "state": "closed",
            "merged": False,
        }
    ]

    finalize_upgrade_issue(
        client=client,
        target_repo=TARGET_REPO,
        issue_number=81,
        outcome="success",
        run_url=GITHUB_RUN_URL,
    )

    assert client.issue["state"] == "open"
    assert client.issue["issue_state"] == "已接纳"


def test_needs_human_comment_summarizes_stages_fixer_and_blocker(tmp_path):
    from scripts.lib.issue_lifecycle import (
        finalize_new_image_issue,
        render_needs_human_summary,
    )

    generation = tmp_path / "generation"
    decision = tmp_path / "decision" / "agents"
    previous_decision = tmp_path / "decisions" / "round1" / "agents"
    generation.mkdir()
    decision.mkdir(parents=True)
    previous_decision.mkdir(parents=True)
    (generation / "image-creator.json").write_text(
        json.dumps({"success": True, "summary": "Created the image files."})
    )
    (generation / "testcase-qa-round1.json").write_text(
        json.dumps(
            {
                "status": "needs_fix",
                "summary": "Runtime command assertion was inconsistent.",
                "issues": [
                    {
                        "severity": "major",
                        "file": "Database/example/tests/test.sh",
                        "description": "Expected UID differs from Dockerfile.",
                    }
                ],
            }
        )
    )
    (generation / "image-qa-round1.json").write_text(
        json.dumps(
            {
                "status": "needs_fix",
                "summary": "Legacy image review must be ignored.",
            }
        )
    )
    (decision / "fixer-native-dual-round3-attempt1.json").write_text(
        json.dumps(
            {
                "success": True,
                "status": "fixed",
                "summary": "Added the missing ARM runtime library.",
                "changes": [
                    {
                        "file": "Database/example/1.0/oe/Dockerfile",
                        "change": "Install libatomic on aarch64.",
                    }
                ],
                "_input_review": {"kind": "native_validation_failure"},
            }
        )
    )
    (previous_decision / "fixer-native-dual-round1-attempt1.json").write_text(
        json.dumps(
            {
                "success": True,
                "status": "fixed",
                "summary": "Pinned the missing build dependency.",
                "changes": ["Install the compiler package."],
                "_input_review": {"kind": "native_validation_failure"},
            }
        )
    )
    (decision / "convergence-report.json").write_text(
        json.dumps(
            {
                "status": "needs-human-review",
                "reason": "native-repair-budget-exhausted",
                "round": 4,
                "repair_attempts": 3,
                "architectures": {
                    "x86_64": {
                        "status": "passed",
                        "checks": {
                            "native_build": True,
                            "runtime_test": True,
                        },
                    },
                    "aarch64": {
                        "status": "failed",
                        "failed_stage": "native_build",
                        "failure": "libatomic.so.1: cannot open shared object file",
                        "classification": {"category": "build-error"},
                    },
                },
            }
        )
    )

    summary = render_needs_human_summary(tmp_path)

    assert "#### 阶段摘要" in summary
    assert "镜像生成" in summary
    assert "Created the image files" in summary
    assert "Image QA" not in summary
    assert "测试用例复核（第 1 轮）" in summary
    assert "Expected UID differs from Dockerfile" in summary
    assert "原生 x86_64：通过" in summary
    assert "原生 aarch64：失败（失败阶段：原生构建）" in summary
    assert "修复第 3 轮，第 1 次尝试：已修复" in summary
    assert "修复第 1 轮，第 1 次尝试：已修复" in summary
    assert "Pinned the missing build dependency" in summary
    assert "Install libatomic on aarch64" in summary
    assert "#### 阻塞原因" in summary
    assert "libatomic.so.1" in summary

    client = TriggerIssueClient(
        _new_trigger_issue(
            issue_state="已接纳",
            issue_state_detail={"title": "已接纳"},
        )
    )
    finalize_new_image_issue(
        client=client,
        target_repo=TARGET_REPO,
        issue_number=64,
        outcome="needs-human-review",
        run_url="https://github.com/Meihan-chen/repo/actions/runs/123",
        failure_evidence_dir=tmp_path,
    )

    comment = client.calls[1][1]["body"]
    assert "#### 阶段摘要" in comment
    assert "#### 阻塞原因" in comment
    assert "libatomic.so.1" in comment


def test_prepare_failure_comment_summarizes_completed_agents_and_blocker(tmp_path):
    from scripts.lib.issue_lifecycle import (
        finalize_new_image_issue,
        render_needs_human_summary,
    )

    generation = tmp_path / "generation-reports"
    generation.mkdir()
    (generation / "image-creator.json").write_text(
        json.dumps({"success": True, "summary": "Created the image files."})
    )
    (generation / "testcase-creator.json").write_text(
        json.dumps({"success": True, "summary": "Created the smoke test."})
    )
    (generation / "generation-failure.json").write_text(
        json.dumps(
            {
                "status": "failed",
                "stage": "agent",
                "role": "testcase_qa",
                "error": (
                    "OpenCode completed without the required JSON contract: "
                    "issues, summary"
                ),
            }
        )
    )

    summary = render_needs_human_summary(tmp_path)

    assert "#### 阶段摘要" in summary
    assert "镜像生成" in summary
    assert "Created the image files" in summary
    assert "测试用例生成" in summary
    assert "Created the smoke test" in summary
    assert "#### 阻塞原因" in summary
    assert "测试用例复核" in summary
    assert "testcase_qa" not in summary
    assert "AI 生成" in summary
    assert "agent" not in summary
    assert "required JSON contract: issues, summary" in summary

    client = TriggerIssueClient(
        _new_trigger_issue(
            issue_state="已接纳",
            issue_state_detail={"title": "已接纳"},
        )
    )
    finalize_new_image_issue(
        client=client,
        target_repo=TARGET_REPO,
        issue_number=64,
        outcome="needs-human-review",
        run_url="https://github.com/Meihan-chen/repo/actions/runs/123",
        failure_evidence_dir=tmp_path,
    )

    comment = client.calls[1][1]["body"]
    assert "需要人工处理" in comment
    assert "需要人工review" not in comment
    assert "三轮自动修复" not in comment
    assert "testcase_qa" not in comment
    assert "required JSON contract: issues, summary" in comment


def test_github_workflow_dispatch_posts_to_rest_api():
    from scripts.lib.issue_lifecycle import dispatch_github_workflow

    calls = []

    class Response:
        status = 204

        def __enter__(self):
            return self

        def __exit__(self, *exc_info):
            return False

    def open_url(request, **kwargs):
        calls.append((request, kwargs))
        return Response()

    dispatch_github_workflow(
        github_token="github-secret",
        github_repository="Meihan-chen/openeuler-docker-images-workflow",
        workflow="create_new_images.yml",
        ref="main",
        inputs={"operation": "scenario_one", "source_run_id": "64"},
        open_url=open_url,
    )

    request, kwargs = calls[0]
    assert request.full_url == (
        "https://api.github.com/repos/"
        "Meihan-chen/openeuler-docker-images-workflow"
        "/actions/workflows/create_new_images.yml/dispatches"
    )
    assert request.get_method() == "POST"
    assert request.get_header("Authorization") == "Bearer github-secret"
    assert json.loads(request.data) == {
        "ref": "main",
        "inputs": {"operation": "scenario_one", "source_run_id": "64"},
    }
    assert kwargs["timeout"] == 30


UPGRADE_ISSUE_TITLE = (
    "【自动升级需求】upgrade grpc to 1.85.4 on openEuler 24.03-lts-sp4"
)


def _upgrade_trigger_issue(**overrides):
    issue = {
        "number": 81,
        "html_url": "https://gitcode.com/example/issues/81",
        "title": UPGRADE_ISSUE_TITLE,
        "body": "",
        "state": "open",
        "issue_state": "新建",
        "issue_state_detail": {"title": "新建"},
    }
    issue.update(overrides)
    return issue


def _upgrade_route_by_title(requests):
    from scripts.lib.issue_router import SCENARIO_UPGRADE

    def route(issue):
        title = str(issue.get("title", ""))
        if title not in requests:
            raise ValueError("unroutable issue")
        return SCENARIO_UPGRADE, requests[title]

    return route


def _upgrade_request(app, version):
    from scripts.lib.issue_lifecycle import UpgradeRequest

    return UpgradeRequest(
        app=app,
        version=version,
        os_version="24.03-lts-sp4",
        source_url=f"https://github.com/{app}/{app}/tree/v{version}",
    )


def test_same_app_same_version_upgrade_issue_is_queued():
    from scripts.lib.issue_lifecycle import _select_routed_issue

    title = (
        "【自动升级需求】upgrade clickhouse to 26.11.5.8 "
        "on openEuler 24.03-lts-sp4"
    )
    busy = _upgrade_trigger_issue(
        number=81,
        title=title,
        issue_state="进行中",
        issue_state_detail={"title": "进行中"},
    )
    queued = _upgrade_trigger_issue(number=82, title=title)
    route = _upgrade_route_by_title(
        {title: _upgrade_request("clickhouse", "26.11.5.8")}
    )

    assert _select_routed_issue([busy, queued], route) is None


def test_same_app_different_version_upgrade_issue_can_be_claimed():
    from scripts.lib.issue_lifecycle import _select_routed_issue

    busy_title = (
        "【自动升级需求】upgrade clickhouse to 26.11.5.8 "
        "on openEuler 24.03-lts-sp4"
    )
    next_title = (
        "【自动升级需求】upgrade clickhouse to 26.11.9.22 "
        "on openEuler 24.03-lts-sp4"
    )
    busy = _upgrade_trigger_issue(
        number=81,
        title=busy_title,
        issue_state="进行中",
        issue_state_detail={"title": "进行中"},
    )
    next_issue = _upgrade_trigger_issue(number=82, title=next_title)
    route = _upgrade_route_by_title(
        {
            busy_title: _upgrade_request("clickhouse", "26.11.5.8"),
            next_title: _upgrade_request("clickhouse", "26.11.9.22"),
        }
    )

    selected = _select_routed_issue([busy, next_issue], route)

    assert selected is next_issue


def test_different_app_upgrade_issue_can_be_claimed():
    from scripts.lib.issue_lifecycle import _select_routed_issue

    busy_title = (
        "【自动升级需求】upgrade clickhouse to 26.11.5.8 "
        "on openEuler 24.03-lts-sp4"
    )
    other_title = (
        "【自动升级需求】upgrade grpc to 1.85.4 on openEuler 24.03-lts-sp4"
    )
    busy = _upgrade_trigger_issue(
        number=81,
        title=busy_title,
        issue_state="进行中",
        issue_state_detail={"title": "进行中"},
    )
    other = _upgrade_trigger_issue(number=82, title=other_title)
    route = _upgrade_route_by_title(
        {
            busy_title: _upgrade_request("clickhouse", "26.11.5.8"),
            other_title: _upgrade_request("grpc", "1.85.4"),
        }
    )

    selected = _select_routed_issue([busy, other], route)

    assert selected is other


def test_task_issue_failure_keeps_in_progress_and_comments():
    from scripts.lib.issue_lifecycle import finalize_upgrade_issue

    client = TriggerIssueClient(
        _upgrade_trigger_issue(
            issue_state="进行中",
            issue_state_detail={"title": "进行中"},
            issue_type="任务",
            issue_type_detail={"title": "任务", "id": 1884},
        )
    )

    finalize_upgrade_issue(
        client=client,
        target_repo=TARGET_REPO,
        issue_number=81,
        outcome="failure",
        run_url=GITHUB_RUN_URL,
        failure_summary="arm64 replay rejected",
    )

    assert [name for name, _ in client.calls] == ["get", "comment"]
    comment = client.calls[1][1]["body"]
    assert "需要人工处理" in comment
    assert "arm64 replay rejected" in comment
    assert client.issue["issue_state"] == "进行中"


def test_suspended_issue_success_is_finalized_after_rerun():
    """手动重跑已挂起的 Issue 并成功时，应能正常收口而不是报状态错误。"""
    from scripts.lib.issue_lifecycle import finalize_upgrade_issue

    client = TriggerIssueClient(
        _upgrade_trigger_issue(
            issue_state="已挂起",
            issue_state_detail={"title": "已挂起"},
        )
    )

    finalize_upgrade_issue(
        client=client,
        target_repo=TARGET_REPO,
        issue_number=81,
        outcome="success",
        run_url=GITHUB_RUN_URL,
        pr_url=(
            "https://gitcode.com/openeuler/openeuler-docker-images/"
            "merge_requests/6755"
        ),
    )

    assert [name for name, _ in client.calls] == ["get", "comment"]
    # 手动重跑成功后 PR 仍在评审：Issue 保持打开，状态不变，合入后由 PR 关闭。
    assert client.issue["state"] == "open"
    assert client.issue["issue_state"] == "已挂起"


@pytest.mark.parametrize(
    ("outcome", "pr_url"),
    [
        ("success", ""),
        (
            "success",
            "https://gitcode.com/openeuler/openeuler-docker-images/pull/4100",
        ),
        ("failure", ""),
    ],
)
def test_upgrade_issue_is_finalized_from_scenario_two_result(
    outcome, pr_url
):
    from scripts.lib.issue_lifecycle import finalize_upgrade_issue

    client = TriggerIssueClient(
        _upgrade_trigger_issue(
            issue_state="已接纳",
            issue_state_detail={"title": "已接纳"},
        )
    )

    finalize_upgrade_issue(
        client=client,
        target_repo=TARGET_REPO,
        issue_number=81,
        outcome=outcome,
        run_url="https://github.com/Meihan-chen/repo/actions/runs/456",
        pr_url=pr_url,
        failure_summary="discover failed",
    )

    expected_calls = ["get"]
    if outcome == "success" and not pr_url:
        expected_calls.append("pulls")
    expected_calls.append("comment")
    assert [name for name, _ in client.calls] == expected_calls
    comment = client.calls[expected_calls.index("comment")][1]["body"]
    assert "actions/runs/456" in comment
    if outcome == "success":
        assert "自动升级流水线" in comment
        if pr_url:
            assert pr_url in comment
            assert "Issue 保持打开" in comment
        else:
            assert "自动升级流水线已完成" in comment
            assert "结果已回写评论" not in comment
            assert "Pull request" not in comment
    else:
        assert "自动升级流水线未完成" in comment
        assert "discover failed" in comment
    # 不回写 Issue 状态：状态保持 Issue 原始值。
    assert client.issue["issue_state"] == "已接纳"
    assert client.issue["state"] == "open"


def test_upgrade_comment_uses_the_shared_result_layout():
    from scripts.lib.issue_lifecycle import finalize_upgrade_issue

    client = TriggerIssueClient(
        _upgrade_trigger_issue(
            issue_state="已接纳",
            issue_state_detail={"title": "已接纳"},
        )
    )

    finalize_upgrade_issue(
        client=client,
        target_repo=TARGET_REPO,
        issue_number=81,
        outcome="failure",
        run_url="https://github.com/Meihan-chen/repo/actions/runs/456",
        summary="- 升级任务：`failure`",
        failure_summary="**Validate x86_64**\n\n```text\nerror: boom\n```",
    )

    body = client.calls[1][1]["body"]
    assert body.startswith("## 自动升级流水线未完成")
    assert "- **场景**：② 应用自动升级" in body
    assert "- **运行记录**：https://github.com/Meihan-chen/repo/actions/runs/456" in body
    assert "### 摘要" in body
    assert "- 升级任务：`failure`" in body
    assert "### 失败摘要" in body
    assert "**Validate x86_64**" in body
