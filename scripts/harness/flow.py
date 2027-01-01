#!/usr/bin/env python3
"""Single public CLI for the phase-one new-image workflow."""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Mapping


PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.lib import ai_provider, upstream_evidence
from scripts.lib.agent_runtime import AgentRuntimeError
from scripts.lib.candidate_bundle import (
    CandidateBundle,
    CandidateBundleError,
)
from scripts.lib.evidence_resolver import freeze_creator_evidence
from scripts.lib.generation_pipeline import (
    GenerationPipelineError,
    lint_dockerfile,
    run_generation_pipeline,
)
from scripts.lib.git_workspace import (
    GitWorkspaceError,
    TargetWorkspace,
    TransientGitWorkspaceError,
)
from scripts.lib.gitcode_client import (
    DeliveryConfig,
    DeliveryConfigError,
    GitCodeClient,
    GitCodeClientError,
)
from scripts.lib.intake.ai_client import OpenAICompatibleAgentClient
from scripts.lib.intake.approval import ApprovalConfig
from scripts.lib.intake.claim_agent import ClaimAgent
from scripts.lib.intake.claim_store import (
    ClaimStoreError,
    GitHubContentsClaimStore,
)
from scripts.lib.intake.models import IntakeContractError
from scripts.lib.intake.recognition_agent import RecognitionAgent
from scripts.lib.intake.registry import RegistrySnapshot
from scripts.lib.intake.router import RoutePolicy
from scripts.lib.intake.service import IntakeScanError, IntakeService
from scripts.lib.issue_lifecycle import (
    ClaimedRoutedIssue,
    IssueLifecycleError,
    UpgradeRequest as IssueUpgradeRequest,
    claim_routed_issue,
    dispatch_github_workflow,
    finalize_new_image_issue,
    finalize_upgrade_issue,
    run_controlled_issue_probe,
    scenario_one_workflow_inputs,
    upgrade_workflow_inputs,
)
from scripts.lib.native_repair import (
    NativeRepairError,
    decide_round,
    validate_native_with_repairs,
)
from scripts.lib.native_validation import (
    NativeValidationError,
    release_run_builders,
    validate_native_image,
    write_infrastructure_failure_evidence,
)
from scripts.lib.oe_upgrade_contract import (
    InvocationOptions,
    UpgradeContractError,
    UpgradeRequest,
    normalize_oe_version,
    normalize_scope,
    parse_upgrade_issue,
    request_key as upgrade_request_key,
)
from scripts.lib.oe_upgrade_candidate import (
    CandidateDerivationError,
    prepare_upgrade_candidate,
)
from scripts.lib.oe_upgrade_planner import UpgradePlannerError, plan_upgrade
from scripts.lib.oe_upgrade_activity import (
    ActivityError,
    WorkerResult,
    ensure_issue_comment,
    failure_marker,
    parse_request_comment,
    reject_issue_request,
    render_failure_comment,
    render_success_comment,
    success_marker,
)
from scripts.lib.oe_upgrade_advance import (
    list_github_workflow_runs,
    parse_workflow_runs,
)
from scripts.lib.oe_upgrade_controller import (
    UpgradeControllerError,
    run_activity,
    verify_worker_start,
)
from scripts.lib.oe_upgrade_dispatcher import (
    UpgradeDispatchError,
    dispatch_pending_tasks,
    resolve_head_sha,
)
from scripts.lib.oe_upgrade_sanitizer import (
    SanitizationError,
    create_checkpoint,
    load_checkpoint,
    sanitize_agent_changes,
)
from scripts.lib.oe_upgrade_test_prep import (
    UpgradeTestPreparationError,
    prepare_upgrade_tests,
)
from scripts.lib.pr_delivery import (
    ForkPRPipelineError,
    GitDeliveryError,
    PRDeliveryError,
    TARGET_SOURCE,
    deliver_validated_candidate,
)
from scripts.lib.task_spec import TaskSpec, TaskSpecError
from scripts.lib.target_contract import (
    TargetContractError,
    validate_add_version_target,
    validate_generated_target,
    validate_new_image_target_base,
)
from scripts.lib.upstream_format_check import run_upstream_format_check
from scripts.harness import phase1_replay as phase1_replay_stage
from scripts.harness.parse_issue import (
    parse_issue_request,
    parse_upgrade_issue_request,
)
from scripts.lib.issue_router import (
    SCENARIO_NEW_IMAGE,
    SCENARIO_OE_UPGRADE,
    SCENARIO_UPGRADE,
    route_issue,
)


def _write_json(path: Path, value: dict) -> None:
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def _redact_secret(value: str, secret: str) -> str:
    return value.replace(secret, "REDACTED") if secret else value


def _print_json(value: dict) -> None:
    print(json.dumps(value, ensure_ascii=False, sort_keys=True))


def _load_task(path: Path) -> TaskSpec:
    return TaskSpec.from_json(path.read_text(encoding="utf-8"))


def _oe_upgrade_request(args: argparse.Namespace) -> None:
    options = parse_upgrade_issue(
        args.issue_number,
        args.title,
        args.body_file.read_text(encoding="utf-8"),
        mode=args.mode,
    )
    request = UpgradeRequest.create(
        tracking_issue_number=options.tracking_issue_number,
        oe_version=options.oe_version,
        scope=options.scope,
        base_sha=args.base_sha,
    )
    _write_json(args.output, request.to_dict())
    _print_json(
        {
            "mode": options.mode,
            "output": str(args.output),
            "request_key": request.request_key,
        }
    )


def _oe_upgrade_plan(args: argparse.Namespace) -> None:
    request = UpgradeRequest.from_json(args.request.read_text(encoding="utf-8"))
    plan = plan_upgrade(args.workspace, request)
    _write_json(args.output, plan.to_dict())
    if args.summary_output is not None:
        summary = plan.summary
        args.summary_output.write_text(
            "## openEuler upgrade plan\n\n"
            f"- MDU: {summary['mdu_count']}\n"
            f"- Tasks: {summary['task_count']}\n"
            f"- Planning failures: {summary['planning_failed_count']}\n"
            f"- Warnings: {summary['warning_count']}\n",
            encoding="utf-8",
        )


def _oe_upgrade_prepare(args: argparse.Namespace) -> None:
    task = _load_task(args.task_spec)
    report = prepare_upgrade_candidate(
        workspace=args.workspace,
        task=task,
        base_sha=args.base_sha,
        report_dir=args.report_dir,
    )
    gates = validate_add_version_target(
        repo=args.workspace,
        task=task,
        base_sha=args.base_sha,
    )
    _write_json(args.report_dir / "add-version-gates.json", gates)
    _print_json(
        {
            "status": gates["status"],
            "task_key": report.task_key,
            "target_directory": report.target_directory,
        }
    )


def _oe_upgrade_test_prepare(args: argparse.Namespace) -> None:
    result = prepare_upgrade_tests(
        workspace=args.workspace,
        task=_load_task(args.task_spec),
        report_path=args.report_dir / "testcase-sanitization.json",
        evidence_dir=args.report_dir,
    )
    _write_json(
        args.report_dir / "test-preparation.json",
        {
            "status": result.status,
            "reused_existing": result.reused_existing,
        },
    )
    _print_json(
        {
            "status": result.status,
            "reused_existing": result.reused_existing,
        }
    )


def _oe_upgrade_advance(args: argparse.Namespace) -> None:
    gitcode_token = os.environ.get("GITCODE_TOKEN", "")
    github_token = os.environ.get("GITHUB_TOKEN", "")
    if not gitcode_token or not github_token:
        raise UpgradeControllerError("GITCODE_TOKEN and GITHUB_TOKEN are required")
    client = GitCodeClient(token=gitcode_token, issue_token=_issue_manage_token())
    if args.issue_number is None:
        raise UpgradeControllerError(
            "--issue-number is required; legacy 【oe-upgrade】 scanning is gone"
        )
    issue = client.get_issue(
        target_repo=args.target_repo, number=args.issue_number
    )
    issue_number = int(issue.get("number", issue.get("iid", 0)))
    if not args.trusted_author.strip():
        raise UpgradeControllerError("trusted GitCode bot author is required")
    persisted_request = None
    if args.mode == "deliver":
        comments = client.list_issue_comments(
            target_repo=args.target_repo, number=issue_number
        )
        try:
            persisted_request = parse_request_comment(
                comments, trusted_author=args.trusted_author
            )
        except ActivityError as error:
            if str(error) != "no trusted upgrade request comment exists":
                raise
    if persisted_request is not None:
        expected_oe = args.oe_version or persisted_request.oe_version
        expected_scope = args.scope or persisted_request.scope
        activity_request_key = persisted_request.request_key
    elif args.oe_version and args.scope:
        # The common intake layer passes validated values explicitly for
        # natural-language Issues that have no legacy template body.
        expected_oe = args.oe_version
        expected_scope = args.scope
        activity_request_key = upgrade_request_key(
            issue_number, normalize_oe_version(args.oe_version)
        )
    else:
        try:
            parsed = parse_upgrade_issue(
                issue_number,
                str(issue.get("title", "")),
                str(issue.get("body", "") or ""),
                mode=args.mode,
            )
        except UpgradeContractError as error:
            reject_issue_request(
                client=client,
                target_repo=args.target_repo,
                issue=issue,
                reason=str(error),
                trusted_author=args.trusted_author,
            )
            rejected = {
                "action": "rejected",
                "issue_number": issue_number,
                "reason": str(error),
            }
            _write_json(args.result_output, rejected)
            _print_json(rejected)
            return
        expected_oe = args.oe_version or parsed.oe_version
        expected_scope = args.scope or parsed.scope
        activity_request_key = upgrade_request_key(
            issue_number, parsed.oe_version
        )
    raw_runs = list_github_workflow_runs(
        github_token=github_token,
        github_repository=args.github_repository,
        workflow=args.worker_workflow,
    )
    runs = parse_workflow_runs(
        raw_runs,
        request_key=activity_request_key,
    )

    def dispatch(*, task: TaskSpec, request: UpgradeRequest, issue_number: int) -> None:
        dispatch_github_workflow(
            github_token=github_token,
            github_repository=args.github_repository,
            workflow=args.worker_workflow,
            ref=args.github_ref,
            inputs={
                "task_spec_json": task.to_json(),
                "tracking_issue_number": str(issue_number),
                "request_key": request.request_key,
                "base_sha": request.base_sha,
                "task_display": (
                    f"{request.request_key} / {task.task_key} / {task.mdu_path}"
                ),
            },
        )

    result = run_activity(
        client=client,
        target_repo=args.target_repo,
        issue=issue,
        workspace=args.workspace,
        mode=args.mode,
        expected_oe_version=expected_oe,
        expected_scope=expected_scope,
        trusted_author=args.trusted_author,
        run_url=args.run_url,
        artifact_name=args.artifact_name,
        runs=runs,
        dispatch=dispatch,
        max_dispatch=args.dispatch_limit,
        skip_single_arch=args.skip_single_arch,
    )
    _write_json(args.plan_output, result.plan.to_dict())
    _write_json(
        args.result_output,
        {
            "action": result.action,
            "request": result.request.to_dict(),
            "states": [state.to_dict() for state in result.states],
            "next_task": (
                result.next_task.to_dict() if result.next_task else None
            ),
            "next_tasks": [task.to_dict() for task in result.next_tasks],
        },
    )
    _print_json(
        {
            "action": result.action,
            "issue_number": issue_number,
            "request_key": result.request.request_key,
            "task_count": len(result.plan.tasks),
        }
    )


def _oe_upgrade_dispatch(args: argparse.Namespace) -> None:
    gitcode_token = os.environ.get("GITCODE_TOKEN", "")
    github_token = os.environ.get("GITHUB_TOKEN", "")
    if not gitcode_token or not github_token:
        raise UpgradeDispatchError("GITCODE_TOKEN and GITHUB_TOKEN are required")
    if args.issue_number <= 0:
        raise UpgradeDispatchError("--issue-number must be a positive integer")
    if not args.trusted_author.strip():
        raise UpgradeDispatchError("trusted GitCode bot author is required")
    client = GitCodeClient(token=gitcode_token, issue_token=_issue_manage_token())
    oe_version = args.oe_version.strip()
    scope = args.scope.strip()
    if not oe_version or not scope:
        issue = client.get_issue(
            target_repo=args.target_repo,
            number=args.issue_number,
        )
        try:
            parsed = parse_upgrade_issue(
                args.issue_number,
                str(issue.get("title", "")),
                str(issue.get("body", "") or ""),
                mode="deliver",
            )
        except UpgradeContractError as error:
            raise UpgradeDispatchError(
                f"cannot determine upgrade request from Issue: {error}"
            ) from error
        oe_version = oe_version or parsed.oe_version
        scope = scope or parsed.scope
    base_sha = args.base_sha.strip() or resolve_head_sha(args.workspace)
    request = UpgradeRequest.create(
        tracking_issue_number=args.issue_number,
        oe_version=oe_version,
        scope=scope,
        base_sha=base_sha,
    )
    raw_runs = list_github_workflow_runs(
        github_token=github_token,
        github_repository=args.github_repository,
        workflow=args.worker_workflow,
    )
    runs = parse_workflow_runs(raw_runs, request_key=request.request_key)

    def dispatch(*, task: TaskSpec, request: UpgradeRequest, issue_number: int) -> None:
        dispatch_github_workflow(
            github_token=github_token,
            github_repository=args.github_repository,
            workflow=args.worker_workflow,
            ref=args.github_ref,
            inputs={
                "task_spec_json": task.to_json(),
                "tracking_issue_number": str(issue_number),
                "request_key": request.request_key,
                "base_sha": request.base_sha,
                "task_display": (
                    f"{request.request_key} / {task.task_key} / {task.mdu_path}"
                ),
            },
        )

    result = dispatch_pending_tasks(
        client=client,
        target_repo=args.target_repo,
        workspace=args.workspace,
        request=request,
        trusted_author=args.trusted_author,
        runs=runs,
        dispatch=dispatch,
        max_dispatch=args.dispatch_limit,
        skip_single_arch=args.skip_single_arch,
        max_running=args.max_running,
    )
    _write_json(args.plan_output, result.plan.to_dict())
    _write_json(
        args.result_output,
        {
            "action": result.action,
            "projection_action": result.projection_action,
            "request": result.request.to_dict(),
            "task_count": len(result.plan.tasks),
            "planning_failed_count": result.plan.summary[
                "planning_failed_count"
            ],
            "active_running": result.active_running,
            "max_running": args.max_running,
            "states": [state.to_dict() for state in result.states],
            "dispatched": [task.to_dict() for task in result.dispatched],
        },
    )
    _print_json(
        {
            "action": result.action,
            "projection_action": result.projection_action,
            "issue_number": args.issue_number,
            "request_key": result.request.request_key,
            "base_sha": request.base_sha,
            "task_count": len(result.plan.tasks),
            "active_running": result.active_running,
            "max_running": args.max_running,
            "dispatched_count": len(result.dispatched),
            "dispatched": [task.mdu_path for task in result.dispatched],
        }
    )


def _oe_upgrade_task_finalize(args: argparse.Namespace) -> None:
    token = os.environ.get("GITCODE_TOKEN", "")
    if not token:
        raise ActivityError("GITCODE_TOKEN is required")
    client = GitCodeClient(token=token, issue_token=_issue_manage_token())
    task = _load_task(args.task_spec)
    try:
        request = UpgradeRequest.create(
            tracking_issue_number=args.issue_number,
            oe_version=task.os_version,
            scope=(task.domain,),
            base_sha=args.base_sha,
        )
    except UpgradeContractError as error:
        raise ActivityError("worker result has invalid request inputs") from error
    if request.request_key != args.request_key:
        raise ActivityError("worker result does not match its upgrade request")
    result = WorkerResult.create(
        request_key=request.request_key,
        task=task,
        outcome=args.outcome,
        reason=args.reason,
        run_id=args.run_id,
        run_url=args.run_url,
        pr_number=args.pr_number,
        pr_url=args.pr_url,
        candidate_digest=args.candidate_digest,
    )
    if args.outcome == "failed":
        marker = failure_marker(request.request_key, task.task_key or "")
        body = render_failure_comment(
            request=request,
            task=task,
            reason=args.reason,
            run_url=args.run_url,
            summary=args.summary,
            artifact_name=args.artifact_name,
        )
    else:
        assert args.pr_number is not None
        marker = success_marker(request.request_key, task.task_key or "")
        body = render_success_comment(
            request=request,
            task=task,
            pr_number=args.pr_number,
            pr_url=args.pr_url,
            run_url=args.run_url,
            artifact_name=args.artifact_name,
            summary=args.summary,
        )
    ensure_issue_comment(
        client=client,
        target_repo=args.target_repo,
        issue_number=args.issue_number,
        body=body,
        marker=marker,
        trusted_author=args.trusted_author,
    )
    _write_json(args.output, result.to_dict())
    _print_json(result.to_dict())


def _oe_upgrade_worker_precheck(args: argparse.Namespace) -> None:
    token = os.environ.get("GITCODE_TOKEN", "")
    if not token:
        raise UpgradeControllerError("GITCODE_TOKEN is required")
    task = _load_task(args.task_spec)
    result = verify_worker_start(
        client=GitCodeClient(token=token, issue_token=_issue_manage_token()),
        target_repo=args.target_repo,
        issue_number=args.issue_number,
        request_key=args.request_key,
        task=task,
        workspace=args.workspace,
        trusted_author=args.trusted_author,
        head_revision=args.head_revision,
        base_sha=args.base_sha or None,
    )
    if args.github_output:
        with args.github_output.open("a", encoding="utf-8") as output:
            output.write(f"proceed={'true' if result.proceed else 'false'}\n")
            output.write(f"reason={result.reason}\n")
    _print_json({"proceed": result.proceed, "reason": result.reason})


def _oe_upgrade_checkpoint(args: argparse.Namespace) -> None:
    checkpoint = create_checkpoint(
        workspace=args.workspace,
        base_sha=args.base_sha,
        task=_load_task(args.task_spec),
        destination=args.destination,
        round_number=args.round,
        agent_role=args.agent_role,
    )
    _print_json(
        {
            "checkpoint_id": checkpoint.checkpoint_id,
            "destination": str(checkpoint.root),
        }
    )


def _oe_upgrade_sanitize(args: argparse.Namespace) -> None:
    report = sanitize_agent_changes(
        workspace=args.workspace,
        base_sha=args.base_sha,
        task=_load_task(args.task_spec),
        checkpoint=load_checkpoint(args.checkpoint),
        report_path=args.report,
    )
    _print_json(
        {
            "clean": report.clean,
            "checkpoint_id": report.checkpoint_id,
            "report": str(args.report),
        }
    )


def _task_spec(args: argparse.Namespace) -> None:
    task = TaskSpec.from_workflow_dispatch(
        {
            "app": args.app,
            "version": args.version,
            "os_version": args.os_version,
            "domain": args.domain,
            "source_url": args.source_url,
        }
    )
    _write_json(args.output, task.to_dict())
    _print_json(
        {
            "branch": task.branch,
            "output": str(args.output),
            "task_id": task.task_id,
        }
    )


def _delivery_config(args: argparse.Namespace) -> None:
    config = DeliveryConfig.from_mapping(
        {
            "environment": args.environment,
            "delivery_mode": args.delivery_mode,
            "target_repo": args.target_repo,
            "push_repo": args.push_repo,
            "target_branch": args.target_branch,
            "duplicate_pr_guard": args.duplicate_pr_guard,
        }
    )
    summary = {
        **asdict(config),
        "allows_branch_push": config.allows_branch_push,
        "allows_pr_create": config.allows_pr_create,
    }
    _write_json(args.output, summary)
    _print_json(summary)


def _candidate_create(args: argparse.Namespace) -> None:
    bundle = CandidateBundle.create(
        args.candidate_dir,
        task=_load_task(args.task_spec),
        base_sha=args.base_sha,
        validated_run_id=args.validated_run_id,
        request_key=args.request_key,
    )
    _print_json(
        {
            "candidate_dir": str(bundle.root),
            "content_sha256": bundle.manifest.content_sha256,
            "task_id": bundle.manifest.task_id,
            "validated_run_id": bundle.manifest.validated_run_id,
        }
    )


def _candidate_verify(args: argparse.Namespace) -> None:
    bundle = CandidateBundle.verify(
        args.candidate_dir,
        expected_run_id=args.expected_run_id,
    )
    _print_json(
        {
            "content_sha256": bundle.manifest.content_sha256,
            "task_id": bundle.manifest.task_id,
            "validated_run_id": bundle.manifest.validated_run_id,
        }
    )


def _fork_deliver(args: argparse.Namespace) -> None:
    token = os.environ.get("GITCODE_TOKEN", "")
    if not token:
        raise ForkPRPipelineError("GITCODE_TOKEN is required")
    push_repo = args.push_repo
    if args.delivery_mode == "fork_pr":
        try:
            _, repository_name = args.target_repo.split("/", maxsplit=1)
        except ValueError as error:
            raise ForkPRPipelineError(
                "target repository must be owner/name"
            ) from error
        derived_push_repo = f"{args.gitcode_username}/{repository_name}"
        if push_repo and push_repo != derived_push_repo:
            raise ForkPRPipelineError(
                "fork push repository must match the GitCode bot username"
            )
        push_repo = derived_push_repo
    config = DeliveryConfig.from_mapping(
        {
            "environment": args.environment,
            "delivery_mode": args.delivery_mode,
            "target_repo": args.target_repo,
            "push_repo": push_repo,
            "target_branch": args.target_branch,
            "duplicate_pr_guard": args.duplicate_pr_guard,
        }
    )
    resource = deliver_validated_candidate(
        candidate_dir=args.candidate_dir,
        expected_run_id=args.expected_run_id,
        workspace_dir=args.workspace,
        target_source=TARGET_SOURCE,
        config=config,
        username=args.gitcode_username,
        token=token,
        delivery_run_id=args.delivery_run_id,
        delivery_run_attempt=args.delivery_run_attempt,
        source_issue_number=args.source_issue_number,
        close_related_issue=args.close_related_issue,
    )
    _print_json(
        {
            "number": resource.number,
            "url": resource.url,
            "validated_run_id": args.expected_run_id,
        }
    )


def _issue_token() -> str:
    """写 Issue 评论与代码交付共用统一 bot token。"""
    return (os.environ.get("GITCODE_TOKEN") or "").strip()


def _issue_manage_token() -> str:
    """只读读取 Issue 用专用 token；未配置时回落到统一 bot token。"""
    return (
        os.environ.get("GITCODE_ISSUE_TOKEN")
        or os.environ.get("GITCODE_TOKEN")
        or ""
    ).strip()


def _issue_contract_test(args: argparse.Namespace) -> None:
    token = _issue_token()
    if not token:
        raise IssueLifecycleError(
            "GITCODE_TOKEN is required"
        )
    resource = run_controlled_issue_probe(
        client=GitCodeClient(token=token, issue_token=_issue_manage_token()),
        target_repo="openeuler/openeuler-docker-images",
        task=_load_task(args.task_spec),
        environment="test",
        operation="failure_issue_contract_test",
        github_run_id=args.github_run_id,
        github_run_url=args.github_run_url,
        failure_stage=args.failure_stage,
    )
    _print_json(
        {
            "number": resource.number,
            "state": "closed",
            "url": resource.url,
        }
    )


def _issue_finalize(args: argparse.Namespace) -> None:
    token = _issue_token()
    if not token:
        raise IssueLifecycleError(
            "GITCODE_TOKEN is required"
        )
    finalize_args = {
        "client": GitCodeClient(token=token, issue_token=_issue_manage_token()),
        "target_repo": args.target_repo,
        "issue_number": args.issue_number,
        "outcome": args.outcome,
        "run_url": args.run_url,
        "pr_url": args.pr_url,
        "summary": getattr(args, "summary", ""),
        "failure_summary": args.failure_summary,
    }
    failure_evidence_dir = getattr(args, "failure_evidence_dir", None)
    if failure_evidence_dir is not None:
        finalize_args["failure_evidence_dir"] = failure_evidence_dir
    finalize_new_image_issue(**finalize_args)
    _print_json(
        {
            "issue_number": args.issue_number,
            "outcome": args.outcome,
        }
    )


def _new_image_task_from_issue(
    title: str,
    body: str,
    registry: RegistrySnapshot | None = None,
) -> TaskSpec:
    fields = parse_issue_request(title, body)
    snapshot = registry if registry is not None else RegistrySnapshot.load()
    raw_app = str(fields["package_name"]).strip()
    entry = snapshot.resolve_app(raw_app)
    app = (
        entry.docker_app
        if entry is not None and entry.docker_app
        else raw_app
    )
    domain = str(fields["domain"]).strip()
    if entry is not None and entry.domain:
        domain = entry.domain
    return TaskSpec.from_workflow_dispatch(
        {
            "app": app,
            "version": fields["app_version"],
            "os_version": fields["os_version"],
            "domain": domain,
            "source_url": fields["source_repo_url"],
        }
    )


def _issue_dispatch(args: argparse.Namespace) -> None:
    """Claim one 【自动升级需求】 Issue and dispatch its scenario."""

    gitcode_token = _issue_token()
    github_token = os.environ.get("GITHUB_TOKEN", "")
    if not gitcode_token:
        raise IssueLifecycleError(
            "GITCODE_TOKEN is required"
        )
    if not github_token:
        raise IssueLifecycleError("GITHUB_TOKEN is required")

    workflows = {
        SCENARIO_NEW_IMAGE: args.new_image_workflow,
        SCENARIO_UPGRADE: args.upgrade_workflow,
        SCENARIO_OE_UPGRADE: args.oe_upgrade_workflow,
    }
    accepted_comments = {
        SCENARIO_NEW_IMAGE: "该请求已接纳，自动镜像流水线已经触发。",
        SCENARIO_UPGRADE: "该升级请求已接纳，自动升级流水线已经触发。",
        SCENARIO_OE_UPGRADE: (
            "该 openEuler 版本升级请求已认领，后续任务请手动派发。"
        ),
    }

    def route(issue: Mapping[str, object]) -> tuple[str, object]:
        title = str(issue.get("title", ""))
        body = str(issue.get("body", "") or "")
        scenario = route_issue(title)
        if scenario == SCENARIO_NEW_IMAGE:
            return scenario, _new_image_task_from_issue(
                title, body, registry=RegistrySnapshot.load()
            )
        if scenario == SCENARIO_UPGRADE:
            fields = parse_upgrade_issue_request(title, body)
            return scenario, IssueUpgradeRequest(
                app=fields["app"],
                version=fields["version"],
                os_version=fields["os_version"],
                source_url=fields["source_url"],
                evidence=upstream_evidence.from_issue_payload(fields["evidence"]),
                os_versions=tuple(fields.get("os_versions") or ()),
            )
        number = int(issue.get("number", issue.get("iid", 0)))
        return scenario, parse_upgrade_issue(number, title, body, mode="plan")

    def dispatch(scenario: str, payload: object, issue_number: int) -> None:
        if scenario == SCENARIO_OE_UPGRADE:
            # 场景三只认领并回评，后续规划/交付必须由人工触发工作流。
            return
        if scenario == SCENARIO_NEW_IMAGE:
            inputs = scenario_one_workflow_inputs(payload, issue_number)
        else:
            inputs = upgrade_workflow_inputs(payload, issue_number)
        dispatch_github_workflow(
            github_token=github_token,
            github_repository=args.github_repository,
            workflow=workflows[scenario],
            ref=args.github_ref,
            inputs=inputs,
        )

    if args.issue_number is None and args.max_issues < 1:
        raise IssueLifecycleError("--max-issues must be a positive integer")
    limit = args.max_issues if args.issue_number is None else 1
    claimed: list[ClaimedRoutedIssue] = []
    # GitCode 评论接口限流：每用户每分钟 50 次，扫描时按 1.5s 间隔节流。
    client = GitCodeClient(
        token=gitcode_token,
        issue_token=_issue_manage_token(),
        comment_interval=1.5,
    )
    for _ in range(limit):
        result = claim_routed_issue(
            client=client,
            target_repo=args.target_repo,
            issue_number=args.issue_number,
            route=route,
            dispatch=dispatch,
            accepted_comments=accepted_comments,
        )
        if result is None:
            break
        claimed.append(result)
    _print_json(
        {
            "dispatched": bool(claimed),
            "issues": [
                {
                    "issue_number": item.number,
                    "issue_url": item.url,
                    "scenario": item.scenario,
                }
                for item in claimed
            ],
        }
    )


def _issue_intake(args: argparse.Namespace) -> None:
    """Run one common Issue intake scan (recognize / approve / claim / dispatch)."""

    gitcode_token = _issue_token()
    github_token = os.environ.get("GITHUB_TOKEN", "")
    if not gitcode_token:
        raise IssueLifecycleError("GITCODE_TOKEN is required")
    if not github_token:
        raise IssueLifecycleError("GITHUB_TOKEN is required")

    client = GitCodeClient(
        token=gitcode_token, issue_token=_issue_manage_token()
    )
    store = GitHubContentsClaimStore(
        token=github_token,
        repository=args.state_repository or args.github_repository,
        branch=args.state_branch,
    )
    registry = RegistrySnapshot.load(args.apps_file)
    approval_config = ApprovalConfig.load(
        whitelist_file=args.whitelist_file,
        approvers_file=args.approvers_file,
    )
    policy = RoutePolicy(
        target_repo=args.target_repo,
        new_image_workflow=args.new_image_workflow,
        upgrade_workflow=args.upgrade_workflow,
        oe_upgrade_workflow=args.oe_upgrade_workflow,
    )

    def dispatch(
        workflow: str,
        inputs: Mapping[str, object],
        issue_number: int,
    ) -> None:
        dispatch_github_workflow(
            github_token=github_token,
            github_repository=args.github_repository,
            workflow=workflow,
            ref=args.github_ref,
            inputs={str(key): str(value) for key, value in inputs.items()},
        )

    recognizer = None
    claim_agent = None
    if ai_provider.api_key():
        ai_client = OpenAICompatibleAgentClient()
        recognizer = RecognitionAgent(ai_client, registry=registry)
        claim_agent = ClaimAgent(ai_client)

    service = IntakeService(
        client=client,
        store=store,
        target_repo=args.target_repo,
        registry=registry,
        approval_config=approval_config,
        route_policy=policy,
        dispatch_workflow=dispatch,
        recognize_fallback=recognizer.recognize if recognizer else None,
        claim_agent=claim_agent.review if claim_agent else None,
    )
    summary = service.run(
        issue_number=args.issue_number,
        max_issues=args.max_issues,
    )
    _print_json(summary)


def _upgrade_issue_finalize(args: argparse.Namespace) -> None:
    token = _issue_token()
    if not token:
        raise IssueLifecycleError(
            "GITCODE_TOKEN is required"
        )
    finalize_upgrade_issue(
        client=GitCodeClient(token=token, issue_token=_issue_manage_token()),
        target_repo=args.target_repo,
        issue_number=args.issue_number,
        outcome=args.outcome,
        run_url=args.run_url,
        pr_url=args.pr_url,
        summary=getattr(args, "summary", ""),
        failure_summary=args.failure_summary,
    )
    _print_json(
        {
            "issue_number": args.issue_number,
            "outcome": args.outcome,
        }
    )


def _target_clone(args: argparse.Namespace) -> None:
    if args.expected_sha:
        workspace = TargetWorkspace.clone_at_sha(
            args.source,
            args.destination,
            branch=args.branch,
            expected_sha=args.expected_sha,
        )
    else:
        workspace = TargetWorkspace.clone(
            args.source,
            args.destination,
            branch=args.branch,
        )
    _print_json(
        {
            "workspace": str(workspace.path),
            "branch": workspace.branch,
            "base_sha": workspace.base_sha,
        }
    )


def _target_new_image_precheck(args: argparse.Namespace) -> None:
    try:
        report = validate_new_image_target_base(
            repo=args.workspace,
            task=_load_task(args.task_spec),
            base_sha=args.base_sha,
        )
    except TargetContractError as error:
        if args.report_dir is not None:
            args.report_dir.mkdir(parents=True, exist_ok=True)
            _write_json(
                args.report_dir / "generation-failure.json",
                {
                    "status": "failed",
                    "stage": "scenario_one_precheck",
                    "role": "workflow",
                    "error": str(error),
                },
            )
        raise
    _print_json(report)


def _target_create_patch(args: argparse.Namespace) -> None:
    workspace = TargetWorkspace.open_existing(
        args.workspace,
        branch=args.branch,
        base_sha=args.base_sha,
    )
    workspace.create_patch(args.output)
    _print_json(
        {
            "workspace": str(workspace.path),
            "base_sha": workspace.base_sha,
            "patch": str(args.output),
            "patch_bytes": args.output.stat().st_size,
        }
    )


def _target_apply_patch(args: argparse.Namespace) -> None:
    workspace = TargetWorkspace.open_existing(
        args.workspace,
        branch=args.branch,
        base_sha=args.base_sha,
    )
    workspace.apply_patch(args.patch)
    _print_json(
        {
            "workspace": str(workspace.path),
            "base_sha": workspace.base_sha,
            "patch": str(args.patch),
        }
    )


def cmd_phase1_generate(args: argparse.Namespace) -> None:
    api_key = ai_provider.api_key()
    if not api_key:
        raise GenerationPipelineError(
            "AI_API_KEY (or DEEPSEEK_API_KEY) is required"
        )
    result = run_generation_pipeline(
        workspace=args.workspace,
        report_dir=args.report_dir,
        task=_load_task(args.task_spec),
        base_sha=args.base_sha,
        executable=args.opencode,
        api_key=api_key,
        image_linter=lambda dockerfile: lint_dockerfile(
            executable=args.hadolint,
            dockerfile=dockerfile,
        ),
        evidence_resolver=freeze_creator_evidence,
    )
    _print_json(
        {
            "status": result.status,
            "qa_fix_rounds": result.qa_fix_rounds,
            "gate_report": dict(result.gate_report),
        }
    )


def cmd_phase1_replay(args: argparse.Namespace) -> None:
    if args.opencode:
        os.environ.setdefault("OPENCODE_BIN", args.opencode)
    phase1_replay_stage.run(
        workspace=args.workspace,
        task_spec_path=args.task_spec,
        base_sha=args.base_sha,
        architecture=args.architecture,
        mode=args.mode,
        patch_out=args.patch_out,
        report_dir=args.report_dir,
        branch=args.branch,
        push=args.push,
        instructions=args.instructions,
    )


def cmd_phase1_native_repair(args: argparse.Namespace) -> None:
    api_key = ai_provider.api_key()
    if not api_key:
        raise NativeRepairError(
            "AI_API_KEY (or DEEPSEEK_API_KEY) is required"
        )
    result = validate_native_with_repairs(
        workspace=args.workspace,
        task=_load_task(args.task_spec),
        base_sha=args.base_sha,
        architecture=args.architecture,
        run_id=args.run_id,
        report_path=args.report,
        junit_path=args.junit,
        repair_report_dir=args.repair_report_dir,
        executable=args.opencode,
        api_key=api_key,
    )
    _print_json(
        {
            "status": result.status,
            "repair_attempts": result.repair_attempts,
            "report": dict(result.report),
        }
    )


def cmd_phase1_native_validate(args: argparse.Namespace) -> None:
    report = validate_native_image(
        workspace=args.workspace,
        task=_load_task(args.task_spec),
        architecture=args.architecture,
        run_id=args.run_id,
        report_path=args.report,
        junit_path=args.junit,
        format_validator=run_upstream_format_check,
        build_key=args.build_key,
    )
    _print_json(report)


def cmd_phase1_infra_evidence(args: argparse.Namespace) -> None:
    report = write_infrastructure_failure_evidence(
        task=_load_task(args.task_spec),
        architecture=args.architecture,
        failed_stage=args.failed_stage,
        failure=args.failure_log.read_text(errors="replace", encoding="utf-8").strip(),
        report_path=args.report,
        junit_path=args.junit,
        attempts=args.attempts,
    )
    _print_json(report)


def cmd_phase1_decide(args: argparse.Namespace) -> None:
    args.report_dir.mkdir(parents=True, exist_ok=True)
    api_key = ai_provider.api_key()
    try:
        task = _load_task(args.task_spec)
        report_paths = {
            "x86_64": args.x86_report,
            "aarch64": args.arm_report,
        }
        required_architectures = (
            task.architectures
            if task.schema_version == 2
            else ("x86_64", "aarch64")
        )
        reports = {
            architecture: json.loads(report_paths[architecture].read_text(encoding="utf-8"))
            for architecture in required_architectures
            if report_paths[architecture] is not None
        }
        evidence_roots = {
            architecture: diagnostics.resolve()
            for architecture, report_path in report_paths.items()
            if report_path is not None
            if (diagnostics := report_path.resolve().parent / "diagnostics").is_dir()
        }
        decision = decide_round(
            workspace=args.workspace,
            task=task,
            base_sha=args.base_sha,
            round_number=args.round,
            max_rounds=args.max_rounds,
            reports=reports,
            report_dir=args.report_dir,
            executable=args.opencode,
            api_key=api_key,
            evidence_roots=evidence_roots,
        )
    except Exception as error:
        error_message = _redact_secret(str(error), api_key)
        try:
            _write_json(
                args.report_dir / f"decision-error-{args.round}.json",
                {
                    "status": "error",
                    "round": args.round,
                    "error_type": type(error).__name__,
                    "error": error_message,
                },
            )
        except Exception as evidence_error:
            print(
                "flow: warning: failed to write decision evidence: "
                f"{_redact_secret(str(evidence_error), api_key)}",
                file=sys.stderr,
            )
        raise
    summary = {
        "converged": decision.converged,
        "round": decision.round_number,
        "repair_attempts": decision.repair_attempts,
        "validated_patch_sha256": decision.validated_patch_sha256,
        "terminal_status": decision.terminal_status,
    }
    _write_json(
        args.report_dir / f"round-decision-{args.round}.json",
        summary,
    )
    if args.github_output:
        with args.github_output.open("a", encoding="utf-8") as stream:
            stream.write(
                f"converged={'true' if decision.converged else 'false'}\n"
            )
            stream.write(f"terminal_status={decision.terminal_status}\n")
    _print_json(summary)


def cmd_phase1_native_release(args: argparse.Namespace) -> None:
    _print_json(
        release_run_builders(
            run_id=args.run_id,
            architecture=args.architecture,
            workspace=args.workspace,
            task_key=args.task_key,
            build_key=args.build_key,
        )
    )


def _add_task_commands(commands: argparse._SubParsersAction) -> None:
    request = commands.add_parser(
        "oe-upgrade-request",
        help="Parse and pin one openEuler upgrade request",
    )
    request.add_argument("--issue-number", required=True, type=int)
    request.add_argument("--title", required=True)
    request.add_argument("--body-file", required=True, type=Path)
    request.add_argument("--mode", required=True, choices=("plan", "deliver"))
    request.add_argument("--base-sha", required=True)
    request.add_argument("--output", required=True, type=Path)
    request.set_defaults(handler=_oe_upgrade_request)

    plan = commands.add_parser(
        "oe-upgrade-plan",
        help="Generate a deterministic plan from a pinned request",
    )
    plan.add_argument("--workspace", required=True, type=Path)
    plan.add_argument("--request", required=True, type=Path)
    plan.add_argument("--output", required=True, type=Path)
    plan.add_argument("--summary-output", type=Path)
    plan.set_defaults(handler=_oe_upgrade_plan)

    prepare = commands.add_parser(
        "oe-upgrade-prepare",
        help="Derive and gate one deterministic add-version candidate",
    )
    prepare.add_argument("--workspace", required=True, type=Path)
    prepare.add_argument("--task-spec", required=True, type=Path)
    prepare.add_argument("--base-sha", required=True)
    prepare.add_argument("--report-dir", required=True, type=Path)
    prepare.set_defaults(handler=_oe_upgrade_prepare)

    test_prepare = commands.add_parser(
        "oe-upgrade-test-prepare",
        help="Validate and reuse existing shared tests for one upgrade candidate",
    )
    test_prepare.add_argument("--workspace", required=True, type=Path)
    test_prepare.add_argument("--task-spec", required=True, type=Path)
    test_prepare.add_argument("--report-dir", required=True, type=Path)
    test_prepare.set_defaults(handler=_oe_upgrade_test_prepare)

    checkpoint = commands.add_parser(
        "oe-upgrade-checkpoint",
        help="Snapshot a gated candidate before an Agent modifies it",
    )
    checkpoint.add_argument("--workspace", required=True, type=Path)
    checkpoint.add_argument("--task-spec", required=True, type=Path)
    checkpoint.add_argument("--base-sha", required=True)
    checkpoint.add_argument("--destination", required=True, type=Path)
    checkpoint.add_argument("--round", required=True, type=int)
    checkpoint.add_argument(
        "--agent-role",
        required=True,
        choices=("code-fixer", "testcase-creator"),
    )
    checkpoint.set_defaults(handler=_oe_upgrade_checkpoint)

    sanitize = commands.add_parser(
        "oe-upgrade-sanitize",
        help="Restore changes outside an Agent role whitelist",
    )
    sanitize.add_argument("--workspace", required=True, type=Path)
    sanitize.add_argument("--task-spec", required=True, type=Path)
    sanitize.add_argument("--base-sha", required=True)
    sanitize.add_argument("--checkpoint", required=True, type=Path)
    sanitize.add_argument("--report", required=True, type=Path)
    sanitize.set_defaults(handler=_oe_upgrade_sanitize)

    advance = commands.add_parser(
        "oe-upgrade-advance",
        help="Recompute one activity and dispatch at most one worker",
    )
    advance.add_argument("--target-repo", required=True)
    advance.add_argument("--issue-number", type=int)
    advance.add_argument("--workspace", required=True, type=Path)
    advance.add_argument("--mode", required=True, choices=("plan", "deliver"))
    advance.add_argument("--oe-version", default="")
    advance.add_argument("--scope", default="")
    advance.add_argument("--trusted-author", required=True)
    advance.add_argument("--run-url", required=True)
    advance.add_argument("--artifact-name", required=True)
    advance.add_argument("--github-repository", required=True)
    advance.add_argument("--github-ref", required=True)
    advance.add_argument("--worker-workflow", default="oe_upgrade_worker.yml")
    advance.add_argument("--dispatch-limit", type=int, default=1)
    advance.add_argument("--skip-single-arch", action="store_true")
    advance.add_argument("--plan-output", required=True, type=Path)
    advance.add_argument("--result-output", required=True, type=Path)
    advance.set_defaults(handler=_oe_upgrade_advance)

    dispatch = commands.add_parser(
        "oe-upgrade-dispatch",
        help="Dispatch pending tasks from one pinned task list without Issue writes",
    )
    dispatch.add_argument("--target-repo", required=True)
    dispatch.add_argument("--issue-number", required=True, type=int)
    dispatch.add_argument("--workspace", required=True, type=Path)
    dispatch.add_argument("--oe-version", default="")
    dispatch.add_argument("--scope", default="")
    dispatch.add_argument("--base-sha", default="")
    dispatch.add_argument("--trusted-author", required=True)
    dispatch.add_argument("--github-repository", required=True)
    dispatch.add_argument("--github-ref", required=True)
    dispatch.add_argument("--worker-workflow", default="oe_upgrade_worker.yml")
    dispatch.add_argument("--dispatch-limit", type=int, default=1)
    dispatch.add_argument("--max-running", type=int, default=0)
    dispatch.add_argument("--skip-single-arch", action="store_true")
    dispatch.add_argument("--plan-output", required=True, type=Path)
    dispatch.add_argument("--result-output", required=True, type=Path)
    dispatch.set_defaults(handler=_oe_upgrade_dispatch)

    finalize = commands.add_parser(
        "oe-upgrade-task-finalize",
        help="Write one worker receipt and an idempotent result comment",
    )
    finalize.add_argument("--target-repo", required=True)
    finalize.add_argument("--issue-number", required=True, type=int)
    finalize.add_argument("--request-key", required=True)
    finalize.add_argument("--base-sha", required=True)
    finalize.add_argument("--task-spec", required=True, type=Path)
    finalize.add_argument(
        "--outcome", required=True, choices=("pr-created", "failed")
    )
    finalize.add_argument("--reason", default="")
    finalize.add_argument("--run-id", required=True)
    finalize.add_argument("--run-url", required=True)
    finalize.add_argument("--pr-number", type=int)
    finalize.add_argument("--pr-url", default="")
    finalize.add_argument("--candidate-digest", default="")
    finalize.add_argument("--summary", default="")
    finalize.add_argument("--artifact-name", required=True)
    finalize.add_argument("--trusted-author", required=True)
    finalize.add_argument("--output", required=True, type=Path)
    finalize.set_defaults(handler=_oe_upgrade_task_finalize)

    precheck = commands.add_parser(
        "oe-upgrade-worker-precheck",
        help="Verify a dispatched worker still owns one pending task",
    )
    precheck.add_argument("--target-repo", required=True)
    precheck.add_argument("--issue-number", required=True, type=int)
    precheck.add_argument("--request-key", required=True)
    precheck.add_argument("--base-sha", default="")
    precheck.add_argument("--task-spec", required=True, type=Path)
    precheck.add_argument("--workspace", required=True, type=Path)
    precheck.add_argument("--trusted-author", required=True)
    precheck.add_argument("--head-revision", default="HEAD")
    precheck.add_argument("--github-output", type=Path)
    precheck.set_defaults(handler=_oe_upgrade_worker_precheck)

    task = commands.add_parser("task-spec")
    task.add_argument("--app", required=True)
    task.add_argument("--version", required=True)
    task.add_argument("--os-version", required=True)
    task.add_argument("--domain", required=True)
    task.add_argument("--source-url", required=True)
    task.add_argument("--output", required=True, type=Path)
    task.set_defaults(handler=_task_spec)

    delivery = commands.add_parser("delivery-config")
    delivery.add_argument("--environment", required=True)
    delivery.add_argument("--delivery-mode", required=True)
    delivery.add_argument("--target-repo", required=True)
    delivery.add_argument("--push-repo", required=True)
    delivery.add_argument("--target-branch", required=True)
    delivery.add_argument("--duplicate-pr-guard", default="")
    delivery.add_argument("--output", required=True, type=Path)
    delivery.set_defaults(handler=_delivery_config)


def _add_candidate_commands(commands: argparse._SubParsersAction) -> None:
    create = commands.add_parser("candidate-create")
    create.add_argument("--candidate-dir", required=True, type=Path)
    create.add_argument("--task-spec", required=True, type=Path)
    create.add_argument("--base-sha", required=True)
    create.add_argument("--validated-run-id", required=True)
    create.add_argument("--request-key", default="")
    create.set_defaults(handler=_candidate_create)

    verify = commands.add_parser("candidate-verify")
    verify.add_argument("--candidate-dir", required=True, type=Path)
    verify.add_argument("--expected-run-id", required=True)
    verify.set_defaults(handler=_candidate_verify)

    clone = commands.add_parser("target-clone")
    clone.add_argument("--source", required=True)
    clone.add_argument("--destination", required=True, type=Path)
    clone.add_argument("--branch", required=True)
    clone.add_argument("--expected-sha", default="")
    clone.set_defaults(handler=_target_clone)

    precheck = commands.add_parser("target-new-image-precheck")
    precheck.add_argument("--workspace", required=True, type=Path)
    precheck.add_argument("--task-spec", required=True, type=Path)
    precheck.add_argument("--base-sha", required=True)
    precheck.add_argument("--report-dir", type=Path)
    precheck.set_defaults(handler=_target_new_image_precheck)

    create_patch = commands.add_parser("target-create-patch")
    create_patch.add_argument("--workspace", required=True, type=Path)
    create_patch.add_argument("--branch", required=True)
    create_patch.add_argument("--base-sha", required=True)
    create_patch.add_argument("--output", required=True, type=Path)
    create_patch.set_defaults(handler=_target_create_patch)

    apply_patch = commands.add_parser("target-apply-patch")
    apply_patch.add_argument("--workspace", required=True, type=Path)
    apply_patch.add_argument("--branch", required=True)
    apply_patch.add_argument("--base-sha", required=True)
    apply_patch.add_argument("--patch", required=True, type=Path)
    apply_patch.set_defaults(handler=_target_apply_patch)


def _add_delivery_commands(commands: argparse._SubParsersAction) -> None:
    fork = commands.add_parser(
        "fork-deliver",
        description=(
            "Promote one exact validate_only artifact and create its GitCode "
            "fork PR. Authentication is read from GITCODE_TOKEN."
        ),
    )
    fork.add_argument("--candidate-dir", required=True, type=Path)
    fork.add_argument("--expected-run-id", required=True)
    fork.add_argument("--delivery-run-id", required=True)
    fork.add_argument("--delivery-run-attempt", required=True)
    fork.add_argument("--workspace", required=True, type=Path)
    fork.add_argument("--source-issue-number", type=int)
    fork.add_argument(
        "--close-related-issue",
        action=argparse.BooleanOptionalAction,
        default=True,
        help=(
            "让关联 Issue 在 PR 合入时自动关闭（默认开启）；"
            "聚合多个 PR 的跟踪 Issue 用 --no-close-related-issue"
        ),
    )
    fork.add_argument(
        "--gitcode-username",
        required=True,
        help="GitCode bot username",
    )
    fork.add_argument("--environment", default="test")
    fork.add_argument("--delivery-mode", default="fork_pr")
    fork.add_argument(
        "--target-repo", default="openeuler/openeuler-docker-images"
    )
    fork.add_argument("--push-repo", default="")
    fork.add_argument("--target-branch", default="master")
    fork.add_argument("--duplicate-pr-guard", default="")
    fork.set_defaults(handler=_fork_deliver)

    issue_probe = commands.add_parser(
        "issue-contract-test",
        description=(
            "Explicit test-only GitCode Issue probe: create, update, comment "
            "and close one [E2E TEST] Issue. Authentication is read from "
            "GITCODE_TOKEN."
        ),
    )
    issue_probe.add_argument("--task-spec", required=True, type=Path)
    issue_probe.add_argument("--github-run-id", required=True)
    issue_probe.add_argument("--github-run-url", required=True)
    issue_probe.add_argument("--failure-stage", required=True)
    issue_probe.set_defaults(handler=_issue_contract_test)

    issue_finalize = commands.add_parser(
        "issue-finalize",
        description="Write a scenario_one result back to its source Issue.",
    )
    issue_finalize.add_argument("--target-repo", required=True)
    issue_finalize.add_argument("--issue-number", required=True, type=int)
    issue_finalize.add_argument(
        "--outcome",
        required=True,
        choices=("success", "failure"),
    )
    issue_finalize.add_argument("--run-url", required=True)
    issue_finalize.add_argument("--pr-url", default="")
    issue_finalize.add_argument("--summary", default="")
    issue_finalize.add_argument("--failure-summary", default="")
    issue_finalize.add_argument("--failure-evidence-dir", type=Path)
    issue_finalize.set_defaults(handler=_issue_finalize)

    issue_dispatch = commands.add_parser(
        "issue-dispatch",
        description=(
            "Claim one 【自动升级需求】 Issue and dispatch its scenario "
            "(add / upgrade / upgrade openEuler)."
        ),
    )
    issue_dispatch.add_argument("--target-repo", required=True)
    issue_dispatch.add_argument("--issue-number", type=int)
    issue_dispatch.add_argument(
        "--max-issues",
        type=int,
        default=1,
        help=(
            "Maximum new Issues claimed per scan run; ignored when "
            "--issue-number is set (default: 1)"
        ),
    )
    issue_dispatch.add_argument("--github-repository", required=True)
    issue_dispatch.add_argument("--github-ref", required=True)
    issue_dispatch.add_argument(
        "--new-image-workflow",
        default="create_new_images.yml",
    )
    issue_dispatch.add_argument(
        "--upgrade-workflow",
        default="upgrade_upstream_versions.yml",
    )
    issue_dispatch.add_argument(
        "--oe-upgrade-workflow",
        default="monitor_oe_upgrade_issues.yml",
    )
    issue_dispatch.set_defaults(handler=_issue_dispatch)

    issue_intake = commands.add_parser(
        "issue-intake",
        description=(
            "Run one common Issue intake scan with approval, ClaimStore and "
            "fail-closed dispatch."
        ),
    )
    issue_intake.add_argument("--target-repo", required=True)
    issue_intake.add_argument("--issue-number", type=int)
    issue_intake.add_argument(
        "--max-issues",
        type=int,
        default=1,
        help=(
            "Maximum Issues dispatched per scan run; ignored when "
            "--issue-number is set (default: 1)"
        ),
    )
    issue_intake.add_argument("--github-repository", required=True)
    issue_intake.add_argument("--github-ref", required=True)
    issue_intake.add_argument(
        "--state-repository",
        default="",
        help="Repository holding the claim state branch (defaults to --github-repository)",
    )
    issue_intake.add_argument(
        "--state-branch",
        default="autopilot-state",
    )
    issue_intake.add_argument("--apps-file", type=Path)
    issue_intake.add_argument("--whitelist-file", type=Path)
    issue_intake.add_argument("--approvers-file", type=Path)
    issue_intake.add_argument(
        "--new-image-workflow",
        default="create_new_images.yml",
    )
    issue_intake.add_argument(
        "--upgrade-workflow",
        default="upgrade_upstream_versions.yml",
    )
    issue_intake.add_argument(
        "--oe-upgrade-workflow",
        default="monitor_oe_upgrade_issues.yml",
    )
    issue_intake.set_defaults(handler=_issue_intake)

    upgrade_finalize = commands.add_parser(
        "upgrade-issue-finalize",
        description="Write a scenario_two result back to its source Issue.",
    )
    upgrade_finalize.add_argument("--target-repo", required=True)
    upgrade_finalize.add_argument("--issue-number", required=True, type=int)
    upgrade_finalize.add_argument(
        "--outcome",
        required=True,
        choices=("success", "failure"),
    )
    upgrade_finalize.add_argument("--run-url", required=True)
    upgrade_finalize.add_argument("--pr-url", default="")
    upgrade_finalize.add_argument("--summary", default="")
    upgrade_finalize.add_argument("--failure-summary", default="")
    upgrade_finalize.set_defaults(handler=_upgrade_issue_finalize)


def _add_generation_commands(commands: argparse._SubParsersAction) -> None:
    generate = commands.add_parser(
        "phase1-generate",
        help="Generate and review one TaskSpec",
    )
    generate.add_argument("--workspace", required=True, type=Path)
    generate.add_argument("--task-spec", required=True, type=Path)
    generate.add_argument("--base-sha", required=True)
    generate.add_argument("--report-dir", required=True, type=Path)
    generate.add_argument("--opencode", required=True, type=Path)
    generate.add_argument("--hadolint", required=True, type=Path)
    generate.set_defaults(handler=cmd_phase1_generate)

    replay = commands.add_parser(
        "phase1-replay",
        help="Replay one candidate Dockerfile in a native container",
    )
    replay.add_argument("--workspace", required=True, type=Path)
    replay.add_argument("--task-spec", required=True, type=Path)
    replay.add_argument("--base-sha", required=True)
    replay.add_argument(
        "--architecture", required=True, choices=("x86_64", "aarch64")
    )
    replay.add_argument(
        "--mode", required=True, choices=("generate", "replay")
    )
    replay.add_argument("--patch-out", required=True, type=Path)
    replay.add_argument("--report-dir", required=True, type=Path)
    replay.add_argument("--branch", default="")
    replay.add_argument("--push", action="store_true")
    replay.add_argument("--instructions", default="")
    replay.add_argument("--opencode", default="")
    replay.set_defaults(handler=cmd_phase1_replay)


def _add_native_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--workspace", required=True, type=Path)
    parser.add_argument("--task-spec", required=True, type=Path)
    parser.add_argument(
        "--architecture",
        required=True,
        choices=("x86_64", "aarch64"),
    )
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--junit", required=True, type=Path)


def _add_native_commands(commands: argparse._SubParsersAction) -> None:
    repair = commands.add_parser(
        "phase1-native-repair",
        help="Run native validation with the bounded Fixer loop",
    )
    _add_native_arguments(repair)
    repair.add_argument("--base-sha", required=True)
    repair.add_argument("--repair-report-dir", required=True, type=Path)
    repair.add_argument("--opencode", required=True, type=Path)
    repair.set_defaults(handler=cmd_phase1_native_repair)

    validate = commands.add_parser(
        "phase1-native-validate",
        help="Run deterministic native validation",
    )
    _add_native_arguments(validate)
    validate.add_argument("--build-key", default="")
    validate.set_defaults(handler=cmd_phase1_native_validate)

    infra = commands.add_parser(
        "phase1-infra-evidence",
        help="Record a retry-exhausted pre-validation infrastructure failure",
    )
    infra.add_argument("--task-spec", required=True, type=Path)
    infra.add_argument(
        "--architecture",
        required=True,
        choices=("x86_64", "aarch64"),
    )
    infra.add_argument(
        "--failed-stage",
        required=True,
        choices=("target_clone",),
    )
    infra.add_argument("--failure-log", required=True, type=Path)
    infra.add_argument("--report", required=True, type=Path)
    infra.add_argument("--junit", required=True, type=Path)
    infra.add_argument("--attempts", required=True, type=int)
    infra.set_defaults(handler=cmd_phase1_infra_evidence)

    decide = commands.add_parser(
        "phase1-decide",
        help="Converge one parallel round, or repair once for the next",
    )
    decide.add_argument("--workspace", required=True, type=Path)
    decide.add_argument("--task-spec", required=True, type=Path)
    decide.add_argument("--base-sha", required=True)
    decide.add_argument("--round", required=True, type=int)
    decide.add_argument("--max-rounds", required=True, type=int)
    decide.add_argument("--x86-report", type=Path)
    decide.add_argument("--arm-report", type=Path)
    decide.add_argument("--report-dir", required=True, type=Path)
    decide.add_argument("--opencode", required=True, type=Path)
    decide.add_argument("--github-output", type=Path)
    decide.set_defaults(handler=cmd_phase1_decide)

    release = commands.add_parser(
        "phase1-native-release",
        help="Release the builders this run owns on one architecture",
    )
    release.add_argument("--workspace", required=True, type=Path)
    release.add_argument(
        "--architecture",
        required=True,
        choices=("x86_64", "aarch64"),
    )
    release.add_argument("--run-id", required=True)
    release.add_argument("--task-key", default="")
    release.add_argument("--build-key", default="")
    release.set_defaults(handler=cmd_phase1_native_release)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="flow",
        description="Phase-one openEuler new-image workflow",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    _add_task_commands(commands)
    _add_candidate_commands(commands)
    _add_delivery_commands(commands)
    _add_generation_commands(commands)
    _add_native_commands(commands)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        args.handler(args)
    except TransientGitWorkspaceError as error:
        print(f"flow: error: {error}", file=sys.stderr)
        return 75
    except (
        AgentRuntimeError,
        CandidateBundleError,
        CandidateDerivationError,
        DeliveryConfigError,
        ForkPRPipelineError,
        GenerationPipelineError,
        GitCodeClientError,
        GitDeliveryError,
        GitWorkspaceError,
        IntakeContractError,
        IntakeScanError,
        ClaimStoreError,
        IssueLifecycleError,
        NativeRepairError,
        NativeValidationError,
        PRDeliveryError,
        SanitizationError,
        ActivityError,
        UpgradeControllerError,
        TargetContractError,
        TaskSpecError,
        UpgradeContractError,
        UpgradePlannerError,
        UpgradeTestPreparationError,
        json.JSONDecodeError,
        OSError,
    ) as error:
        print(f"flow: error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
