#!/usr/bin/env bash
# 后台监控：维持场景三活动同时有 12 个 queued/in_progress worker。
# 直接读取本地任务清单并通过 GitHub API 派发 oe_upgrade_worker.yml，
# 不依赖 GitHub workflow 做队列监控。
set -euo pipefail

TOKEN_FILE="${TOKEN_FILE:-/etc/oe-issue-poll/token}"
REPO="${REPO:-cosdt/openeuler-docker-autopilot}"
WORKFLOW="${WORKFLOW:-oe_upgrade_worker.yml}"
REF="${REF:-main}"
TASK_LIST_FILE="${TASK_LIST_FILE:-/etc/oe-issue-poll/oe-upgrade-task-list.json}"
TARGET_RUNNING="${TARGET_RUNNING:-12}"
POLL_SECONDS="${POLL_SECONDS:-30}"

TOKEN="$(tr -d ' \r\n' < "${TOKEN_FILE}")"
if [ -z "${TOKEN}" ]; then
  echo "token file ${TOKEN_FILE} is empty" >&2
  exit 1
fi
if [ ! -s "${TASK_LIST_FILE}" ]; then
  echo "task list file ${TASK_LIST_FILE} is missing or empty" >&2
  exit 1
fi
case "${TARGET_RUNNING}" in
  ''|*[!0-9]*|0)
    echo "TARGET_RUNNING must be a positive integer" >&2
    exit 2
    ;;
esac
case "${POLL_SECONDS}" in
  ''|*[!0-9]*|0)
    echo "POLL_SECONDS must be a positive integer" >&2
    exit 2
    ;;
esac

exec env \
  GH_TOKEN="${TOKEN}" \
  REPO="${REPO}" \
  WORKFLOW="${WORKFLOW}" \
  REF="${REF}" \
  TASK_LIST_FILE="${TASK_LIST_FILE}" \
  TARGET_RUNNING="${TARGET_RUNNING}" \
  POLL_SECONDS="${POLL_SECONDS}" \
  python3 - <<'PY'
import json
import os
import sys
import time
import urllib.error
import urllib.request

repo = os.environ["REPO"]
workflow = os.environ["WORKFLOW"]
ref = os.environ["REF"]
token = os.environ["GH_TOKEN"]
target = int(os.environ["TARGET_RUNNING"])
poll_seconds = int(os.environ["POLL_SECONDS"])
task_list_file = os.environ["TASK_LIST_FILE"]

with open(task_list_file, encoding="utf-8") as stream:
    plan = json.load(stream)
request = plan["request"]
request_key = request["request_key"]
tracking_issue_number = str(request["tracking_issue_number"])
base_sha = request["base_sha"]
tasks = plan["tasks"]
print(
    f"monitor started: request_key={request_key} tasks={len(tasks)} "
    f"target={target} poll={poll_seconds}s",
    flush=True,
)

headers = {
    "Authorization": f"Bearer {token}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
    "Content-Type": "application/json",
}


def api_request(url, *, payload=None, method="GET"):
    data = (
        json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if payload is not None
        else None
    )
    request_obj = urllib.request.Request(
        url, data=data, headers=headers, method=method
    )
    with urllib.request.urlopen(request_obj, timeout=30) as response:
        body = response.read().decode("utf-8", errors="replace")
        return response.status, (json.loads(body) if body else None)


def list_worker_runs():
    runs = []
    page = 1
    while page <= 10:
        url = (
            f"https://api.github.com/repos/{repo}/actions/workflows/"
            f"{workflow}/runs?per_page=100&page={page}"
        )
        _, payload = api_request(url)
        batch = payload.get("workflow_runs", []) if isinstance(payload, dict) else []
        if not isinstance(batch, list):
            raise RuntimeError("GitHub workflow runs response is invalid")
        runs.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return runs


def dispatch_task(task):
    payload = {
        "ref": ref,
        "inputs": {
            "task_spec_json": json.dumps(task, ensure_ascii=False, sort_keys=True),
            "tracking_issue_number": tracking_issue_number,
            "request_key": request_key,
            "base_sha": base_sha,
            "task_display": (
                f"{request_key} / {task['task_key']} / {task['mdu_path']}"
            ),
        },
    }
    url = (
        f"https://api.github.com/repos/{repo}/actions/workflows/"
        f"{workflow}/dispatches"
    )
    status, _ = api_request(url, payload=payload, method="POST")
    if status not in (200, 201, 204):
        raise RuntimeError(f"workflow dispatch failed: HTTP {status}")


recent_dispatched = {}
while True:
    try:
        runs = list_worker_runs()
        attempted = set()
        active = set()
        for run in runs:
            if not isinstance(run, dict):
                continue
            title = str(run.get("display_title") or "")
            parts = title.split(" / ")
            if (
                len(parts) < 4
                or parts[0] != "oe-upgrade"
                or parts[1] != request_key
            ):
                continue
            task_key = parts[2]
            attempted.add(task_key)
            if str(run.get("status", "")) in {"queued", "in_progress"}:
                active.add(task_key)
        now = time.monotonic()
        for key in list(recent_dispatched):
            if key in attempted:
                recent_dispatched.pop(key, None)
            elif now - recent_dispatched[key] > 300:
                recent_dispatched.pop(key, None)
        effective_active = active | set(recent_dispatched)
        pending = [
            task
            for task in tasks
            if task["task_key"] not in attempted
            and task["task_key"] not in recent_dispatched
        ]
        deficit = max(0, target - len(effective_active))
        if deficit and pending:
            to_dispatch = pending[:deficit]
            print(
                f"active={len(active)} pending_inflight={len(recent_dispatched)} "
                f"deficit={deficit} dispatching={len(to_dispatch)}",
                flush=True,
            )
            for task in to_dispatch:
                try:
                    dispatch_task(task)
                except Exception as error:  # continue; retry next poll
                    print(
                        f"dispatch failed for {task['mdu_path']}: {error}",
                        file=sys.stderr,
                        flush=True,
                    )
                    break
                recent_dispatched[task["task_key"]] = time.monotonic()
                print(f"dispatched {task['mdu_path']}", flush=True)
        elif deficit and not pending:
            print(
                f"active={len(active)} deficit={deficit} but no pending tasks",
                flush=True,
            )
    except Exception as error:
        print(f"monitor cycle failed: {error}", file=sys.stderr, flush=True)
    time.sleep(poll_seconds)
PY
