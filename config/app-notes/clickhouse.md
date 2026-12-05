<!-- oe-app-note:auto:26.10.10.3-stable/24.03-lts-sp4 -->
## 自动沉淀：26.10.10.3-stable / 24.03-lts-sp4

## aarch64 CPU 兼容性（新发现，重要）
ClickHouse 官方 aarch64 release 二进制按 ARMv8.3-A 编译：gdb 复现首个 SIGILL 指令为 `ldaprb`（ARMv8.3 RCpc load-acquire），位于 `__xray_init`（启动期 ctor 即执行）。Kunpeng 920（HiSilicon implementer 0x48 / part 0xd01，ARMv8.2-A，/proc/cpuinfo 无 rcpc/lse/sve）上执行 `clickhouse-server`/`clickhouse-client --version` 即 `Illegal instruction`(exit 132)，RPM 的 `%post`（`clickhouse install`）同样崩溃导致 `clickhouse` 用户未创建（后续报 `id: 'clickhouse': no such user`）。该问题在 26.10.4.207 同样存在，属上游二进制与硬件的固有冲突，非本次升级引入。openEuler dnf（OS/EPOL/everything）无 clickhouse 包；上游源码构建强制 Clang 21（cmake/tools.cmake）且需数小时。aarch64 落地需改用针对 ARMv8.2 的源码构建或非官方 ARMv8.2 制品。

## test.sh 版本比较
镜像目录名为 `<ver>-stable`，但二进制 `--version`/`SELECT version()` 输出纯版本号 `<ver>`（不带 `-stable`）。test.sh 必须用 `${EXPECTED_VERSION%-stable}` 归一化后再比较，否则稳定版镜像的版本校验必失败。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:v26.10.2.103-stable/24.03-lts-sp4 -->
## 自动沉淀：v26.10.2.103-stable / 24.03-lts-sp4

ClickHouse 官方 release 的下载路径使用完整 tag（`v<ver>-stable`），而 RPM/制品文件名使用纯版本号 `<ver>`（不带 `v`/`-stable`）。Dockerfile 需同时设 `ARG VERSION=<ver>`（拼制品名）和 `ARG TAG=v<ver>-stable`（拼下载路径）；确定性校验要求目标 tag 字样以字面量出现，`ARG TAG=v<ver>-stable` 即可满足。x86_64 上 RPM `%post` 会正确创建 `clickhouse` 用户，`getent`/`useradd` 兜底为幂等 no-op；该兜底用于覆盖 aarch64 Kunpeng 下 RPM `%post`（`clickhouse install`）触发 Illegal instruction 崩溃导致用户未创建的问题。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:26.11.5.8/24.03-lts-sp4 -->
## 自动沉淀：26.11.5.8 / 24.03-lts-sp4

26.11.5.8-stable 仍提供完整的官方 RPM 集（clickhouse-server/common-static/client，x86_64 与 aarch64 均 200），命名模式 clickhouse-{pkg}-${VERSION}.{x86_64|aarch64}.rpm 继续有效；install_candidates 可能只给出单个 arm64 tgz，但二进制 RPM 安装仍是该版本最可靠路径。docker build 自检约 99s（yum install 三包 + 依赖 sudo/shadow/libsemanage 占主导），运行后 /ping 返回 Ok、SELECT version() 返回 26.11.5.8。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:26.11.9.22/24.03-lts-sp4 -->
## 自动沉淀：26.11.9.22 / 24.03-lts-sp4

ClickHouse 官方 release 的 .rpm 在 openEuler 24.03-lts-sp4 基础镜像里用 rpm 4.18.2 解析失败（`tag[0]: BAD, tag 100 type 6 offset 0 count 1 len 0`，文件 sha256 与 GitHub 资产一致，非下载损坏，26.10/26.11 各版本均如此）。改用官方 `clickhouse-common-static-<ver>-<amd64|arm64>.tgz` 单二进制：先 `dnf/yum install -y sudo shadow wget`（基础镜像缺 useradd/groupadd，install 需要；entrypoint initdb 需要 wget），再解压并执行 `clickhouse install --user clickhouse --group clickhouse`，它会生成 /usr/bin 下的 server/client 符号链接、/etc/clickhouse-server 配置树和 clickhouse 用户。安装后 /ping 返回 Ok、SELECT version() 为纯版本号。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:26.11.8.18/24.03-lts-sp4 -->
## 自动沉淀：26.11.8.18 / 24.03-lts-sp4

## 26.11.8.18 二进制安装要点

- 官方 release 的 `.rpm` 资产由新版 rpm 工具链构建，openEuler 24.03 的 rpm 4.18.2 无法解析（`tag[0]: BAD ... not an rpm package`），即使文件下载完整也装不上。改用官方 `.tgz` 包（common-static/server/client），解压到 `/` 后依次执行各包 `install/doinst.sh` 即可完成用户、目录与配置安装。
- tgz 架构名是 `amd64`/`arm64`，不是 RPM 的 `x86_64`/`aarch64`，`TARGETARCH` 需映射到该命名。
- openEuler 基础镜像缺少 `findutils`，而 `doinst.sh` 依赖 `find`；需先 `yum install -y sudo shadow findutils`，否则 doinst 静默跳过文件搬移并导致 `clickhouse: command not found`。
- 安装完成后 `clickhouse-server --version`、`/ping` 与 `SELECT version()` 均返回 26.11.8.18。
<!-- /oe-app-note:auto -->
