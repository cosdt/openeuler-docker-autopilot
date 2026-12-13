#!/usr/bin/env bash
# 在 hwy2 上注册两个专用单测 Runner（标签 oe-unit-test）。
#
# 用法（root）：
#   ./install.sh <github-token>
#
# token 需要 repo 权限（注册 runner 用）。脚本向 GitHub 换取一次性注册令牌，
# 令牌只存在于本进程内存，不落盘、不写日志。
#
# 可用环境变量覆盖：
#   REPO        默认 cosdt/openeuler-docker-autopilot
#   RUNNER_HOME 默认 /opt/oe-unit-test-runners
#   VERSION     Runner 版本；留空则用 GitHub 提供的最新版本
#   COUNT       注册几个实例，默认 2
#   RUNNER_USER Runner 运行账户；留空则取机器上第一个普通用户
set -euo pipefail

REPO="${REPO:-cosdt/openeuler-docker-autopilot}"
RUNNER_HOME="${RUNNER_HOME:-/opt/oe-unit-test-runners}"
COUNT="${COUNT:-2}"
LABELS="oe-unit-test"

if [ "$(id -u)" -ne 0 ]; then
  echo "请用 root 运行（sudo $0 <token>）" >&2
  exit 1
fi

if [ "$#" -lt 1 ] || [ -z "$1" ]; then
  echo "用法：$0 <github-token>" >&2
  exit 1
fi

TOKEN="$1"

# Runner 不能以 root 身份执行作业；沿用机器上已有的普通账户。
if [ -z "${RUNNER_USER:-}" ]; then
  RUNNER_USER="$(getent passwd | awk -F: '$3>=1000 && $3<65534 {print $1}' | head -n1)"
fi
if [ -z "${RUNNER_USER}" ]; then
  echo "找不到可用的非 root 账户；用 RUNNER_USER=<用户名> 指定" >&2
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

for index in $(seq 1 "${COUNT}"); do
  NAME="hwy2-unit-test-${index}"
  DIR="${RUNNER_HOME}/${NAME}"

  echo "==> 配置 ${NAME}（${DIR}）"
  if [ -f "${DIR}/.runner" ]; then
    echo "    已注册，先移除旧配置"
    (cd "${DIR}" && sudo -u "${RUNNER_USER}" ./config.sh remove --unattended --token "${REGISTRATION_TOKEN}") || true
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

  sudo -u "${RUNNER_USER}" bash -c "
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

unset REGISTRATION_TOKEN

echo
echo "已注册 ${COUNT} 个 Runner："
for index in $(seq 1 "${COUNT}"); do
  echo "  ${RUNNER_HOME}/hwy2-unit-test-${index}  (labels: ${LABELS})"
done
echo
echo "在 GitHub 上确认："
echo "  https://github.com/${REPO}/settings/actions/runners"
