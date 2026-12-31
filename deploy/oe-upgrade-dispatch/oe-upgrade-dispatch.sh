#!/usr/bin/env bash
# 从轮询机（hwy2）每 10 分钟派发场景三独立手动派发器
# dispatch_oe_upgrade_tasks.yml，绕过 GitHub Actions schedule 不准时的问题。
# 与 oe-issue-poll.sh / runner-disk-guard.sh 共用同一个 token 文件。
set -euo pipefail

TOKEN_FILE="${TOKEN_FILE:-/etc/oe-issue-poll/token}"
REPO="${REPO:-cosdt/openeuler-docker-autopilot}"
WORKFLOW="${WORKFLOW:-dispatch_oe_upgrade_tasks.yml}"
REF="${REF:-main}"
TRACKING_ISSUE_NUMBER="${TRACKING_ISSUE_NUMBER:-2234}"
DISPATCH_LIMIT="${DISPATCH_LIMIT:-1}"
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
case "${DISPATCH_LIMIT}" in
  ''|*[!0-9]*|0)
    echo "DISPATCH_LIMIT must be a positive integer" >&2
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

# -L 必须保留：仓库迁移 / 改名后 GitHub 会 301 到新 id，而 `curl -f` 对 3xx 不报错，
# 缺了 -L 会静默空转（systemd 仍显示 SUCCESS）。
curl -fsSL --max-time 30 -X POST \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Accept: application/vnd.github+json" \
  -H "X-GitHub-Api-Version: 2022-11-28" \
  "https://api.github.com/repos/${REPO}/actions/workflows/${WORKFLOW}/dispatches" \
  -d "{\"ref\":\"${REF}\",\"inputs\":{\"tracking_issue_number\":\"${TRACKING_ISSUE_NUMBER}\",\"oe_version\":\"\",\"scope\":\"\",\"base_sha\":\"\",\"dispatch_limit\":\"${DISPATCH_LIMIT}\",\"skip_single_arch\":\"${SKIP_SINGLE_ARCH}\"}}"
