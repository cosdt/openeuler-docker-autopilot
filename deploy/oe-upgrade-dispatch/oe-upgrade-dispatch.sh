#!/usr/bin/env bash
# 轮询机（hwy2）监控：维持场景三活动同时运行 8 个 worker；
# 不足 8 个且没有正在排队的派发器时，直接触发独立手动派发器补齐缺口。
# 与 oe-issue-poll.sh / runner-disk-guard.sh 共用同一个 token 文件。
set -euo pipefail

TOKEN_FILE="${TOKEN_FILE:-/etc/oe-issue-poll/token}"
REPO="${REPO:-cosdt/openeuler-docker-autopilot}"
WORKFLOW="${WORKFLOW:-dispatch_oe_upgrade_tasks.yml}"
REF="${REF:-main}"
TRACKING_ISSUE_NUMBER="${TRACKING_ISSUE_NUMBER:-2234}"
REQUEST_KEY="${REQUEST_KEY:-0121fd4f8f6bc3ea}"
TARGET_RUNNING="${TARGET_RUNNING:-8}"
SKIP_SINGLE_ARCH="${SKIP_SINGLE_ARCH:-true}"

TOKEN="$(tr -d ' \r\n' < "${TOKEN_FILE}")"
if [ -z "${TOKEN}" ]; then
  echo "token file ${TOKEN_FILE} is empty" >&2
  exit 1
fi

case "${TRACKING_ISSUE_NUMBER}" in
  ''|*[!0-9]*|0)
    echo "TRACKING_ISSUE_NUMBER must be a positive integer" >&2
    exit 2
    ;;
esac
case "${TARGET_RUNNING}" in
  ''|*[!0-9]*|0)
    echo "TARGET_RUNNING must be a positive integer" >&2
    exit 2
    ;;
esac
case "${SKIP_SINGLE_ARCH}" in
  true|false) ;;
  *)
    echo "SKIP_SINGLE_ARCH must be true or false" >&2
    exit 2
    ;;
esac
if [ "${#REQUEST_KEY}" -ne 16 ]; then
  echo "REQUEST_KEY must be 16 hex characters" >&2
  exit 2
fi

DEFICIT="$(GH_TOKEN="${TOKEN}" REPO="${REPO}" DISPATCH_WORKFLOW="${WORKFLOW}" \
  WORKER_WORKFLOW="oe_upgrade_worker.yml" REQUEST_KEY="${REQUEST_KEY}" \
  TARGET_RUNNING="${TARGET_RUNNING}" python3 - <<'PY'
import json
import os
import sys
import urllib.request

repo = os.environ["REPO"]
token = os.environ["GH_TOKEN"]
request_key = os.environ["REQUEST_KEY"]
target = int(os.environ["TARGET_RUNNING"])


def workflow_runs(workflow, status):
    url = (
        f"https://api.github.com/repos/{repo}/actions/workflows/"
        f"{workflow}/runs?status={status}&per_page=100"
    )
    request = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


active_tasks = set()
for status in ("queued", "in_progress"):
    payload = workflow_runs("oe_upgrade_worker.yml", status)
    for run in payload.get("workflow_runs", []):
        if not isinstance(run, dict):
            continue
        title = str(run.get("display_title") or "")
        parts = title.split(" / ")
        if (
            len(parts) >= 4
            and parts[0] == "oe-upgrade"
            and parts[1] == request_key
            and str(run.get("status", "")) in {"queued", "in_progress"}
        ):
            active_tasks.add(parts[2])

active_dispatcher = False
for status in ("queued", "in_progress"):
    payload = workflow_runs(os.environ["DISPATCH_WORKFLOW"], status)
    if int(payload.get("total_count", 0)) > 0:
        active_dispatcher = True
        break

deficit = max(0, target - len(active_tasks))
print(f"active={len(active_tasks)} target={target} deficit={deficit} "
      f"dispatcher_active={int(active_dispatcher)}", file=sys.stderr)
if active_dispatcher:
    print(0)
else:
    print(deficit)
PY
)"

if [ "${DEFICIT}" -le 0 ]; then
  echo "skip dispatch: active capacity is full or dispatcher already running"
  exit 0
fi

# -L 必须保留：仓库迁移 / 改名后 GitHub 会 301 到新 id，而 `curl -f` 对 3xx 不报错，
# 缺了 -L 会静默空转（systemd 仍显示 SUCCESS）。
curl -fsSL --max-time 30 -X POST \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Accept: application/vnd.github+json" \
  -H "X-GitHub-Api-Version: 2022-11-28" \
  "https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches" \
  -d "{\"ref\":\"${REF}\",\"inputs\":{\"tracking_issue_number\":\"${TRACKING_ISSUE_NUMBER}\",\"oe_version\":\"\",\"scope\":\"\",\"base_sha\":\"\",\"dispatch_limit\":\"${DEFICIT}\",\"max_running\":\"${TARGET_RUNNING}\",\"skip_single_arch\":\"${SKIP_SINGLE_ARCH}\"}}"
