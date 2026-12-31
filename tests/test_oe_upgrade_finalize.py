import json

from types import SimpleNamespace


def _task():
    from scripts.lib.task_spec import TaskSpec

    return TaskSpec.from_workflow_dispatch(
        {
            "schema_version": 2,
            "scenario": "oe-upgrade",
            "app": "redis",
            "image_name": "redis",
            "version": "8.2.1",
            "os_version": "26.03-lts",
            "domain": "Database",
            "source_url": "",
            "mdu_path": "Database/redis",
            "derive_from": "8.2.1/24.03-lts-sp4",
            "architectures": ["x86_64", "aarch64"],
        }
    )


class Client:
    def __init__(self):
        self.comments = []
        self.writes = 0

    def list_issue_comments(self, **_):
        return list(self.comments)

    def create_issue_comment(self, **kwargs):
        self.writes += 1
        self.comments.append(
            {"body": kwargs["body"], "user": {"login": "oe-bot"}}
        )


def _run_finalize(monkeypatch, tmp_path, **overrides):
    from scripts.harness import flow
    from scripts.lib.oe_upgrade_contract import request_key

    client = Client()
    monkeypatch.setenv("GITCODE_TOKEN", "token")
    monkeypatch.setattr(flow, "GitCodeClient", lambda **_kw: client)
    task = _task()
    spec = tmp_path / "task-spec.json"
    spec.write_text(task.to_json(), encoding="utf-8")
    output = tmp_path / "worker-result.json"
    base_sha = "1" * 40
    values = {
        "target_repo": "openeuler/openeuler-docker-images",
        "issue_number": 2234,
        "request_key": request_key(2234, task.os_version),
        "base_sha": base_sha,
        "task_spec": spec,
        "outcome": "pr-created",
        "reason": "",
        "run_id": "123",
        "run_url": "https://github.example/actions/runs/123",
        "pr_number": 7,
        "pr_url": "https://gitcode.com/openeuler/openeuler-docker-images/pulls/7",
        "candidate_digest": "sha256:" + "a" * 64,
        "summary": "prepare=success, package=success, delivery=success",
        "artifact_name": "oe-upgrade-worker-123",
        "trusted_author": "oe-bot",
        "output": output,
    }
    values.update(overrides)
    flow._oe_upgrade_task_finalize(SimpleNamespace(**values))
    return client, output


def test_finalize_success_writes_issue_comment_and_links_pr_without_request_comment(
    monkeypatch, tmp_path
):
    client, output = _run_finalize(monkeypatch, tmp_path)

    assert client.writes == 1
    body = client.comments[0]["body"]
    assert "已创建 PR" in body
    assert "已关联跟踪 Issue" in body
    assert "https://gitcode.com/openeuler/openeuler-docker-images/pulls/7" in body
    assert "oe-upgrade-success:" in body
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["outcome"] == "pr-created"
    assert result["pr_number"] == 7


def test_finalize_failure_writes_failure_marker_without_request_comment(
    monkeypatch, tmp_path
):
    client, output = _run_finalize(
        monkeypatch,
        tmp_path,
        outcome="failed",
        reason="build",
        pr_number=None,
        pr_url="",
        candidate_digest="",
        summary="prepare=success, package=failure, delivery=skipped",
    )

    assert client.writes == 1
    body = client.comments[0]["body"]
    assert "失败原因：构建失败" in body
    assert "<!-- oe-upgrade-reason:build -->" in body
    assert "oe-upgrade-failure:" in body
    result = json.loads(output.read_text(encoding="utf-8"))
    assert result["outcome"] == "failed"
    assert result["reason"] == "build"
