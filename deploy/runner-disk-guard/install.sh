#!/usr/bin/env bash
# 在轮询机（hwy2）上安装 Runner Disk Guard 定时器。
#
# 用法（root）：
#   ./install.sh
#
# 依赖：与 oe-issue-poll.timer 相同——/etc/oe-issue-poll/token 中已有可用的 GitHub token。
#
# 可用环境变量覆盖：
#   TOKEN_FILE    默认 /etc/oe-issue-poll/token
#   REPO          默认 cosdt/openeuler-docker-autopilot
#   WORKFLOW      默认 runner_disk_guard.yml
#   REF           默认 main
set -euo pipefail

TOKEN_FILE="${TOKEN_FILE:-/etc/oe-issue-poll/token}"
REPO="${REPO:-cosdt/openeuler-docker-autopilot}"
WORKFLOW="${WORKFLOW:-runner_disk_guard.yml}"
REF="${REF:-main}"

if [ "$(id -u)" -ne 0 ]; then
  echo "请用 root 运行（sudo $0）" >&2
  exit 1
fi

if [ ! -s "${TOKEN_FILE}" ]; then
  echo "缺少 token 文件：${TOKEN_FILE}" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DISPATCH_SRC="${SCRIPT_DIR}/runner-disk-guard.sh"
SERVICE_SRC="${SCRIPT_DIR}/runner-disk-guard.service"
TIMER_SRC="${SCRIPT_DIR}/runner-disk-guard.timer"
DISPATCH_DST="/usr/local/bin/runner-disk-guard.sh"
SERVICE_DST="/etc/systemd/system/runner-disk-guard.service"
TIMER_DST="/etc/systemd/system/runner-disk-guard.timer"

for file in "${DISPATCH_SRC}" "${SERVICE_SRC}" "${TIMER_SRC}"; do
  if [ ! -f "${file}" ]; then
    echo "缺少文件：${file}" >&2
    exit 1
  fi
done

# 派发脚本里的默认值可由环境变量覆盖；安装时把实际取值固化进去。
sed \
  -e "s|^TOKEN_FILE=.*|TOKEN_FILE=\"${TOKEN_FILE}\"|" \
  -e "s|^REPO=.*|REPO=\"${REPO}\"|" \
  -e "s|^WORKFLOW=.*|WORKFLOW=\"${WORKFLOW}\"|" \
  -e "s|^REF=.*|REF=\"${REF}\"|" \
  "${DISPATCH_SRC}" > "${DISPATCH_DST}"
chmod 0755 "${DISPATCH_DST}"

install -m 0644 "${SERVICE_SRC}" "${SERVICE_DST}"
install -m 0644 "${TIMER_SRC}" "${TIMER_DST}"

systemctl daemon-reload
systemctl enable --now runner-disk-guard.timer
systemctl restart runner-disk-guard.timer
if ! systemctl is-active --quiet runner-disk-guard.timer; then
  echo "runner-disk-guard.timer 未能启动或未处于 active 状态" >&2
  exit 1
fi

echo "已安装："
echo "  ${DISPATCH_DST}"
echo "  ${SERVICE_DST}"
echo "  ${TIMER_DST}"
echo
systemctl list-timers --all runner-disk-guard.timer
