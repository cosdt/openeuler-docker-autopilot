#!/usr/bin/env bash
# 在轮询机（hwy2）上安装场景三后台并发监控服务。
# 服务持续监控队列，维持 TARGET_RUNNING（默认 12）个 queued/in_progress worker，
# 不足时直接通过 GitHub API 派发 oe_upgrade_worker.yml。
#
# 用法（root）：
#   ./install.sh
#
# 可用环境变量覆盖：
#   TOKEN_FILE      默认 /etc/oe-issue-poll/token
#   REPO            默认 cosdt/openeuler-docker-autopilot
#   WORKFLOW        默认 oe_upgrade_worker.yml
#   REF             默认 main
#   TASK_LIST_FILE  默认 /etc/oe-issue-poll/oe-upgrade-task-list.json
#   TARGET_RUNNING  默认 12
#   POLL_SECONDS    默认 30
set -euo pipefail

TOKEN_FILE="${TOKEN_FILE:-/etc/oe-issue-poll/token}"
REPO="${REPO:-cosdt/openeuler-docker-autopilot}"
WORKFLOW="${WORKFLOW:-oe_upgrade_worker.yml}"
REF="${REF:-main}"
TASK_LIST_FILE="${TASK_LIST_FILE:-/etc/oe-issue-poll/oe-upgrade-task-list.json}"
TARGET_RUNNING="${TARGET_RUNNING:-12}"
POLL_SECONDS="${POLL_SECONDS:-30}"

if [ "$(id -u)" -ne 0 ]; then
  echo "请用 root 运行（sudo $0）" >&2
  exit 1
fi
if [ ! -s "${TOKEN_FILE}" ]; then
  echo "缺少 token 文件：${TOKEN_FILE}" >&2
  exit 1
fi
if [ ! -s "${TASK_LIST_FILE}" ]; then
  echo "缺少任务清单：${TASK_LIST_FILE}" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DISPATCH_SRC="${SCRIPT_DIR}/oe-upgrade-dispatch.sh"
SERVICE_SRC="${SCRIPT_DIR}/oe-upgrade-dispatch.service"
DISPATCH_DST="/usr/local/bin/oe-upgrade-dispatch.sh"
SERVICE_DST="/etc/systemd/system/oe-upgrade-dispatch.service"
OLD_TIMER_DST="/etc/systemd/system/oe-upgrade-dispatch.timer"

for file in "${DISPATCH_SRC}" "${SERVICE_SRC}"; do
  if [ ! -f "${file}" ]; then
    echo "缺少文件：${file}" >&2
    exit 1
  fi
done

sed \
  -e "s|^TOKEN_FILE=.*|TOKEN_FILE=\"${TOKEN_FILE}\"|" \
  -e "s|^REPO=.*|REPO=\"${REPO}\"|" \
  -e "s|^WORKFLOW=.*|WORKFLOW=\"${WORKFLOW}\"|" \
  -e "s|^REF=.*|REF=\"${REF}\"|" \
  -e "s|^TASK_LIST_FILE=.*|TASK_LIST_FILE=\"${TASK_LIST_FILE}\"|" \
  -e "s|^TARGET_RUNNING=.*|TARGET_RUNNING=\"${TARGET_RUNNING}\"|" \
  -e "s|^POLL_SECONDS=.*|POLL_SECONDS=\"${POLL_SECONDS}\"|" \
  "${DISPATCH_SRC}" > "${DISPATCH_DST}"
chmod 0755 "${DISPATCH_DST}"
install -m 0644 "${SERVICE_SRC}" "${SERVICE_DST}"

systemctl disable --now oe-upgrade-dispatch.timer 2>/dev/null || true
rm -f "${OLD_TIMER_DST}"
systemctl daemon-reload
systemctl enable --now oe-upgrade-dispatch.service
systemctl restart oe-upgrade-dispatch.service
if ! systemctl is-active --quiet oe-upgrade-dispatch.service; then
  echo "oe-upgrade-dispatch.service 未能启动或未处于 active 状态" >&2
  exit 1
fi

echo "已安装并启动后台监控："
echo "  ${DISPATCH_DST}"
echo "  ${SERVICE_DST}"
echo
systemctl status oe-upgrade-dispatch.service --no-pager -l | head -20
