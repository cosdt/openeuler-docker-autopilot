#!/usr/bin/env bash
# 在 hwy2 上注册专用单测 Runner（标签 oe-unit-test）。
#
# 用法（root）：
#   ./install.sh <github-token>
#   ./install.sh --token-file /etc/oe-issue-poll/token
#
# token 需要 repo 权限（注册 runner 用）。脚本向 GitHub 换取一次性注册令牌，
# 令牌只存在于本进程内存，不落盘、不写日志。hwy2 上已有 /etc/oe-issue-poll/token
# （root 600），可直接用 --token-file 复用，无需另外申请。
#
# 布局与本机已有的 hwy2-issue-poll Runner 保持一致：
#   - 目录     /opt/oe-unit-test-runners/hwy2-unit-test-{1..COUNT}
#   - 运行账户 root（与现有 Runner 相同；本机没有普通用户）
#   - 服务     actions.runner.<repo>.hwy2-unit-test-N.service，ExecStart=runsvc.sh
#
# 可用环境变量覆盖：
#   REPO        默认 cosdt/openeuler-docker-autopilot
#   RUNNER_HOME 默认 /opt/oe-unit-test-runners
#   VERSION     Runner 版本；留空则用 GitHub 提供的最新版本
#   COUNT       注册几个实例，默认 1（每台机器只保留一个实例）
#   RUNNER_USER Runner 运行账户，默认 root
set -euo pipefail

REPO="${REPO:-cosdt/openeuler-docker-autopilot}"
RUNNER_HOME="${RUNNER_HOME:-/opt/oe-unit-test-runners}"
COUNT="${COUNT:-1}"
LABELS="oe-unit-test"
RUNNER_USER="${RUNNER_USER:-root}"

if [ "$(id -u)" -ne 0 ]; then
  echo "请用 root 运行（sudo $0 <token>）" >&2
  exit 1
fi

if [ "$#" -lt 1 ] || [ -z "$1" ]; then
  echo "用法：$0 <github-token>" >&2
  echo "      $0 --token-file /etc/oe-issue-poll/token" >&2
  exit 1
fi

if [ "$1" = "--token-file" ]; then
  TOKEN_FILE="${2:?--token-file 需要路径}"
  if [ ! -s "${TOKEN_FILE}" ]; then
    echo "token 文件不存在或为空：${TOKEN_FILE}" >&2
    exit 1
  fi
  TOKEN="$(cat "${TOKEN_FILE}")"
else
  TOKEN="$1"
fi

if ! id -u "${RUNNER_USER}" >/dev/null 2>&1; then
  echo "账户不存在：${RUNNER_USER}" >&2
  exit 1
fi

echo "==> 换取一次性注册令牌"
REGISTRATION_TOKEN="$(
  curl -fsSL -X POST \
    -H "Authorization: Bearer ${TOKEN}" \
    -H "Accept: application/vnd.github+json" \
    -H "X-GitHub-Api-Version: 2022-11-28" \
    "https://api.github.com/repos/${REPO}/actions/runners/registration-token" \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])'
)" || REGISTRATION_TOKEN=""
if [ -z "${REGISTRATION_TOKEN}" ]; then
  echo "换取注册令牌失败：token 无效或没有 repo 权限" >&2
  exit 1
fi

if [ -n "${VERSION:-}" ]; then
  RUNNER_VERSION="${VERSION}"
else
  echo "==> 查询最新 Runner 版本"
  RUNNER_VERSION="$(
    curl -fsSL https://api.github.com/repos/actions/runner/releases/latest \
      | python3 -c 'import json,sys; print(json.load(sys.stdin)["tag_name"].lstrip("v"))'
  )" || RUNNER_VERSION=""
fi
if [ -z "${RUNNER_VERSION}" ]; then
  echo "无法确定 Runner 版本" >&2
  exit 1
fi

ARCH="$(uname -m)"
case "${ARCH}" in
  x86_64) RUNNER_ARCH="x64" ;;
  aarch64|arm64) RUNNER_ARCH="arm64" ;;
  *) echo "不支持的架构：${ARCH}" >&2; exit 1 ;;
esac

TARBALL="actions-runner-linux-${RUNNER_ARCH}-${RUNNER_VERSION}.tar.gz"
URL="https://github.com/actions/runner/releases/download/v${RUNNER_VERSION}/${TARBALL}"

mkdir -p "${RUNNER_HOME}"

# 已经是目标账户时直接执行，避免依赖可能不存在的 sudo。
if [ "$(id -un)" = "${RUNNER_USER}" ]; then
  AS_RUNNER() { "$@"; }
else
  AS_RUNNER() { sudo -u "${RUNNER_USER}" "$@"; }
fi

for index in $(seq 1 "${COUNT}"); do
  NAME="hwy2-unit-test-${index}"
  DIR="${RUNNER_HOME}/${NAME}"

  echo "==> 配置 ${NAME}（${DIR}）"
  if [ -f "${DIR}/.runner" ]; then
    echo "    已注册，先移除旧配置"
    (cd "${DIR}" && AS_RUNNER ./config.sh remove --unattended --token "${REGISTRATION_TOKEN}") || true
  fi
  # 先停掉可能残留的服务，否则 rm -rf 后 systemd 仍指向已删除的目录。
  if [ -f "${DIR}/svc.sh" ]; then
    (cd "${DIR}" && ./svc.sh stop && ./svc.sh uninstall) || true
  fi
  rm -rf -- "${DIR}"
  mkdir -p "${DIR}"

  if [ ! -f "${RUNNER_HOME}/${TARBALL}" ]; then
    echo "    下载 ${TARBALL}"
    curl -fsSL -o "${RUNNER_HOME}/${TARBALL}" "${URL}"
  fi
  tar -xzf "${RUNNER_HOME}/${TARBALL}" -C "${DIR}"

  # 只有 Runner 自己的目录归 runner 用户；下载的压缩包保持 root，避免被作业改写。
  chown -R "${RUNNER_USER}:${RUNNER_USER}" "${DIR}"

  AS_RUNNER bash -c "
    set -euo pipefail
    cd '${DIR}'
    ./config.sh \
      --unattended \
      --url 'https://github.com/${REPO}' \
      --token '${REGISTRATION_TOKEN}' \
      --name '${NAME}' \
      --labels '${LABELS}' \
      --work '_work' \
      --replace
    ./svc.sh install '${RUNNER_USER}'
    ./svc.sh start
  "
  echo "    ${NAME} 已启动"
done

# 缩容时清理超出 COUNT 的历史实例，避免旧 Runner 仍被调度。
for existing in "${RUNNER_HOME}"/hwy2-unit-test-*; do
  [ -d "${existing}" ] || continue
  base="$(basename "${existing}")"
  idx="${base#hwy2-unit-test-}"
  case "${idx}" in ''|*[!0-9]*) continue ;; esac
  if [ "${idx}" -le "${COUNT}" ]; then
    continue
  fi
  echo "==> 卸载多余实例 ${base}（${existing}）"
  if [ -f "${existing}/.runner" ]; then
    (cd "${existing}" && AS_RUNNER ./config.sh remove --unattended --token "${REGISTRATION_TOKEN}") || true
  fi
  if [ -f "${existing}/svc.sh" ]; then
    (cd "${existing}" && ./svc.sh stop && ./svc.sh uninstall) || true
  fi
  rm -rf -- "${existing}"
done

unset REGISTRATION_TOKEN

echo
echo "已注册 ${COUNT} 个 Runner："
for index in $(seq 1 "${COUNT}"); do
  echo "  ${RUNNER_HOME}/hwy2-unit-test-${index}  (labels: ${LABELS})"
done
echo
echo "在 GitHub 上确认："
echo "  https://github.com/${REPO}/settings/actions/runners"
