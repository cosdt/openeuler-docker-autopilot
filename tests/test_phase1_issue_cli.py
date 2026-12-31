import argparse
import json
from dataclasses import dataclass
from types import SimpleNamespace

import pytest


def _task_file(tmp_path):
    path = tmp_path / "task.json"
    path.write_text(
        json.dumps(
            {
                "app": "kvrocks",
                "version": "2.16.0",
                "os_version": "24.03-lts-sp4",
                "domain": "Database",
                "source_url": (
                    "https://github.com/apache/kvrocks/tree/v2.16.0"
                ),
                "scenario": "new-image",
            }
        )
    )
    return path


@dataclass(frozen=True)
class Resource:
    number: int = 19
    url: str = "https://gitcode.com/example/issues/19"


def test_issue_contract_handler_is_fixed_to_explicit_test_operation(
    tmp_path, monkeypatch, capsys
):
    from scripts.harness import flow

    calls = []
    client = object()
    monkeypatch.setenv("GITCODE_TOKEN", "secret")
    monkeypatch.delenv("GITCODE_ISSUE_TOKEN", raising=False)
    monkeypatch.setattr(
        flow,
        "GitCodeClient",
        lambda **kwargs: calls.append(("client", kwargs)) or client,
    )
    monkeypatch.setattr(
        flow,
        "run_controlled_issue_probe",
        lambda **kwargs: calls.append(("probe", kwargs)) or Resource(),
    )

    flow._issue_contract_test(
        argparse.Namespace(
            task_spec=_task_file(tmp_path),
            github_run_id="123456",
            github_run_url=(
                "https://github.com/cosdt/"
                "openeuler-docker-autopilot/actions/runs/123456"
            ),
            failure_stage="aarch64-build",
        )
    )

    assert calls[0] == (
        "client", {"token": "secret", "issue_token": "secret"}
    )
    probe = calls[1][1]
    assert probe["client"] is client
    assert probe["target_repo"] == "openeuler/openeuler-docker-images"
    assert probe["environment"] == "test"
    assert probe["operation"] == "failure_issue_contract_test"
    assert probe["github_run_id"] == "123456"
    assert probe["github_run_url"] == (
        "https://github.com/cosdt/"
        "openeuler-docker-autopilot/actions/runs/123456"
    )
    assert json.loads(capsys.readouterr().out) == {
        "number": 19,
        "state": "closed",
        "url": "https://gitcode.com/example/issues/19",
    }


def test_issue_contract_handler_splits_read_and_write_tokens(
    tmp_path, monkeypatch
):
    from scripts.harness import flow

    calls = []
    monkeypatch.setenv("GITCODE_TOKEN", "bot-secret")
    monkeypatch.setenv("GITCODE_ISSUE_TOKEN", "issue-secret")
    monkeypatch.setattr(
        flow,
        "GitCodeClient",
        lambda **kwargs: calls.append(kwargs) or object(),
    )
    monkeypatch.setattr(
        flow,
        "run_controlled_issue_probe",
        lambda **kwargs: Resource(),
    )

    flow._issue_contract_test(
        argparse.Namespace(
            task_spec=_task_file(tmp_path),
            github_run_id="123456",
            github_run_url="https://github.com/example/repo/actions/runs/123456",
            failure_stage="aarch64-build",
        )
    )

    assert calls == [{"token": "bot-secret", "issue_token": "issue-secret"}]


def test_issue_contract_handler_requires_token_before_client_or_probe(
    tmp_path, monkeypatch
):
    from scripts.harness import flow
    from scripts.lib.issue_lifecycle import IssueLifecycleError

    calls = []
    monkeypatch.delenv("GITCODE_TOKEN", raising=False)
    monkeypatch.setattr(
        flow,
        "GitCodeClient",
        lambda **kwargs: calls.append("client"),
    )
    monkeypatch.setattr(
        flow,
        "run_controlled_issue_probe",
        lambda **kwargs: calls.append("probe"),
    )

    with pytest.raises(IssueLifecycleError, match="GITCODE_TOKEN"):
        flow._issue_contract_test(
            argparse.Namespace(
                task_spec=_task_file(tmp_path),
                github_run_id="123456",
                github_run_url="https://github.com/example/repo/actions/runs/123456",
                failure_stage="aarch64-build",
            )
        )

    assert calls == []


def test_issue_finalize_handler_updates_the_exact_source_issue(
    monkeypatch, capsys
):
    from scripts.harness import flow

    calls = []
    client = object()
    monkeypatch.setenv("GITCODE_TOKEN", "gitcode-secret")
    monkeypatch.setattr(
        flow,
        "GitCodeClient",
        lambda **kwargs: client,
    )
    monkeypatch.setattr(
        flow,
        "finalize_new_image_issue",
        lambda **kwargs: calls.append(kwargs),
    )

    flow._issue_finalize(
        argparse.Namespace(
            target_repo="openeuler/openeuler-docker-images",
            issue_number=64,
            outcome="success",
            run_url="https://github.com/example/repo/actions/runs/123",
            pr_url="https://gitcode.com/example/repo/pull/9",
            failure_summary="",
        )
    )

    assert calls == [
        {
            "client": client,
            "target_repo": "openeuler/openeuler-docker-images",
            "issue_number": 64,
            "outcome": "success",
            "run_url": "https://github.com/example/repo/actions/runs/123",
            "pr_url": "https://gitcode.com/example/repo/pull/9",
            "summary": "",
            "failure_summary": "",
        }
    ]
    assert json.loads(capsys.readouterr().out) == {
        "issue_number": 64,
        "outcome": "success",
    }


def test_issue_trigger_commands_exist_on_the_shared_flow_cli():
    from scripts.harness import flow

    dispatch = flow._parser().parse_args(
        [
            "issue-dispatch",
            "--target-repo",
            "openeuler/openeuler-docker-images",
            "--issue-number",
            "64",
            "--max-issues",
            "3",
            "--github-repository",
            "Meihan-chen/openeuler-docker-images-workflow",
            "--github-ref",
            "main",
        ]
    )
    finalize = flow._parser().parse_args(
        [
            "issue-finalize",
            "--target-repo",
            "openeuler/openeuler-docker-images",
            "--issue-number",
            "64",
            "--outcome",
            "failure",
            "--run-url",
            "https://github.com/example/repo/actions/runs/123",
        ]
    )

    assert dispatch.handler is flow._issue_dispatch
    assert dispatch.max_issues == 3
    assert finalize.handler is flow._issue_finalize


def test_new_image_issue_resolves_manifest_display_name_to_docker_app():
    from scripts.harness import flow

    body = (
        "| 字段 | 值 |\n"
        "| :--- | :--- |\n"
        "| **软件名** | Apache HTTP Server |\n"
        "| **源码仓库** | https://github.com/apache/httpd |\n"
        "| **软件版本** | 2.4.72 |\n"
        "| **openEuler 版本** | 24.03-LTS-SP4 |\n"
    )
    task = flow._new_image_task_from_issue(
        "【新增镜像需求】add Apache HTTP Server on openEuler",
        body,
    )

    assert task.app == "httpd"
    assert task.version == "2.4.72"
    assert task.os_version == "24.03-lts-sp4"
    assert task.domain == "Others"


def test_issue_dispatch_oe_upgrade_only_claims_and_comments(monkeypatch, capsys):
    from scripts.harness import flow

    class Client:
        def __init__(self, **kwargs):
            self.comments = []

        def get_issue(self, **kwargs):
            return {
                "number": 88,
                "html_url": "https://gitcode.com/example/issues/88",
                "title": "【自动升级需求】upgrade openEuler to 24.03-LTS-SP5",
                "body": (
                    "| 字段 | 值 |\n"
                    "| :--- | :--- |\n"
                    "| **openEuler 目标版本** | 24.03-lts-sp5 |\n"
                    "| **领域** | all |\n"
                ),
                "state": "open",
                "issue_state": "新建",
            }

        def list_issue_comments(self, **kwargs):
            return list(self.comments)

        def create_issue_comment(self, **kwargs):
            self.comments.append({"body": kwargs["body"]})
            return {"id": len(self.comments)}

    clients = []
    monkeypatch.setenv("GITCODE_TOKEN", "secret")
    monkeypatch.setenv("GITHUB_TOKEN", "github-token")
    monkeypatch.setattr(
        flow,
        "GitCodeClient",
        lambda **kwargs: clients.append(Client(**kwargs)) or clients[-1],
    )
    monkeypatch.setattr(
        flow,
        "dispatch_github_workflow",
        lambda **kwargs: (_ for _ in ()).throw(
            AssertionError("scenario three must not auto-dispatch")
        ),
    )

    flow._issue_dispatch(
        argparse.Namespace(
            target_repo="openeuler/openeuler-docker-images",
            issue_number=88,
            max_issues=1,
            github_repository="cosdt/openeuler-docker-autopilot",
            github_ref="main",
            new_image_workflow="create_new_images.yml",
            upgrade_workflow="upgrade_upstream_versions.yml",
            oe_upgrade_workflow="monitor_oe_upgrade_issues.yml",
        )
    )

    assert len(clients) == 1
    assert len(clients[0].comments) == 1
    body = clients[0].comments[0]["body"]
    assert "已认领" in body
    assert "oe-autopilot:accepted" in body
    result = json.loads(capsys.readouterr().out)
    assert result["issues"][0]["issue_number"] == 88


def test_issue_dispatch_number_filter_is_optional_for_production_selection():
    from scripts.harness import flow

    dispatch = flow._parser().parse_args(
        [
            "issue-dispatch",
            "--target-repo",
            "openeuler/openeuler-docker-images",
            "--github-repository",
            "cosdt/openeuler-docker-autopilot",
            "--github-ref",
            "main",
        ]
    )

    assert dispatch.issue_number is None
    assert dispatch.max_issues == 1
