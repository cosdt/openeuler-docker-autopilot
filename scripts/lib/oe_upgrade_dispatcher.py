"""Side-effect-free dispatcher for one openEuler upgrade task list."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from scripts.lib.oe_upgrade_activity import ResolvedTaskState, parse_failure_reasons
from scripts.lib.oe_upgrade_advance import (
    PullRequestView,
    RunView,
    resolve_advance,
    target_state_index,
)
from scripts.lib.oe_upgrade_contract import UpgradeRequest
from scripts.lib.oe_upgrade_planner import UpgradePlan, plan_upgrade
from scripts.lib.task_spec import TaskSpec


class UpgradeDispatchError(RuntimeError):
    """Raised when a manual dispatch request is inconsistent."""


Dispatch = Callable[..., None]


@dataclass(frozen=True)
class DispatchProjection:
    request: UpgradeRequest
    plan: UpgradePlan
    states: tuple[ResolvedTaskState, ...]
    action: str
    projection_action: str
    dispatched: tuple[TaskSpec, ...]
    active_running: int = 0


def _git(repo: Path, *args: str) -> str:
    completed = subprocess.run(
        ["git", *args],
        cwd=repo,
        check=False,
        capture_output=True,
        text=True,
        errors="replace",
    )
    if completed.returncode != 0:
        raise UpgradeDispatchError(
            completed.stderr.strip() or f"git {' '.join(args)} failed"
        )
    return completed.stdout.strip()


def resolve_head_sha(repo: Path) -> str:
    return _git(repo, "rev-parse", "HEAD")


def _pull_views(raw: Sequence[Mapping[str, object]]) -> tuple[PullRequestView, ...]:
    views: list[PullRequestView] = []
    for item in raw:
        number = item.get("number")
        if number is None:
            continue
        views.append(
            PullRequestView(
                number=int(number),
                url=str(item.get("url", "")),
                title=str(item.get("title", "")),
                body=str(item.get("body", "")),
                head=str(item.get("head", "")),
                base=str(item.get("base", "")),
                state=str(item.get("state", "")),
                merged=bool(item.get("merged")),
            )
        )
    return tuple(views)


def _eligible_tasks(
    tasks: Sequence[TaskSpec], *, skip_single_arch: bool
) -> tuple[TaskSpec, ...]:
    if not skip_single_arch:
        return tuple(tasks)
    return tuple(
        task
        for task in tasks
        if {"x86_64", "aarch64"}.issubset(set(task.architectures))
    )


def dispatch_pending_tasks(
    *,
    client: Any,
    target_repo: str,
    workspace: Path,
    request: UpgradeRequest,
    trusted_author: str,
    runs: Sequence[RunView],
    dispatch: Dispatch,
    max_dispatch: int = 1,
    skip_single_arch: bool = False,
    max_running: int = 0,
) -> DispatchProjection:
    """Plan, select pending tasks, and dispatch them without touching Issue comments."""

    if max_dispatch < 1:
        raise UpgradeDispatchError("max_dispatch must be a positive integer")
    if max_running < 0:
        raise UpgradeDispatchError("max_running must be a non-negative integer")
    active_running = len(
        {
            run.task_key
            for run in runs
            if run.status in {"queued", "in_progress"}
        }
    )
    effective_limit = max_dispatch
    if max_running > 0:
        effective_limit = min(
            max_dispatch, max(0, max_running - active_running)
        )
    plan = plan_upgrade(workspace, request)
    eligible = _eligible_tasks(plan.tasks, skip_single_arch=skip_single_arch)
    if len(eligible) != len(plan.tasks):
        plan = replace(
            plan,
            tasks=eligible,
            summary={**plan.summary, "task_count": len(eligible)},
        )
    if effective_limit == 0:
        return DispatchProjection(
            request=request,
            plan=plan,
            states=(),
            action="capacity-full",
            projection_action="capacity-full",
            dispatched=(),
            active_running=active_running,
        )
    comments = client.list_issue_comments(
        target_repo=target_repo,
        number=request.tracking_issue_number,
    )
    failure_reasons = parse_failure_reasons(
        comments,
        request_key=request.request_key,
        trusted_author=trusted_author,
    )
    pull_requests = _pull_views(
        client.list_pull_requests(
            target_repo=target_repo,
            state="all",
            base="master",
        )
    )
    base_targets = target_state_index(workspace, request.base_sha, plan.tasks)
    head_sha = _git(workspace, "rev-parse", "HEAD")
    head_targets = target_state_index(workspace, head_sha, plan.tasks)
    projection = resolve_advance(
        request=request,
        tasks=plan.tasks,
        base_targets=base_targets,
        head_targets=head_targets,
        pull_requests=pull_requests,
        failure_reasons=failure_reasons,
        runs=runs,
        max_dispatch=effective_limit,
    )
    dispatched: tuple[TaskSpec, ...] = ()
    if projection.next_tasks:
        for task in projection.next_tasks:
            dispatch(
                task=task,
                request=request,
                issue_number=request.tracking_issue_number,
            )
        dispatched = projection.next_tasks
    return DispatchProjection(
        request=request,
        plan=plan,
        states=projection.states,
        action="dispatched" if dispatched else projection.action,
        projection_action=projection.action,
        dispatched=dispatched,
        active_running=active_running,
    )
