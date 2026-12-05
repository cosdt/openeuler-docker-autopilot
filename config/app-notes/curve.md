<!-- oe-app-note:auto:2.6.0/24.03-lts-sp4 -->
## 自动沉淀：2.6.0 / 24.03-lts-sp4

- curve v2.6.0-latest(release2.6) 的 `thirdparties/brpc/brpc.patch` 不含 GCC11+ 修复；从 master 提交 b71f944 下载 `thirdparties/brpc/fix-gcc11.patch` 后追加到 WORKSPACE 的 brpc patches 列表，可在 brpc.patch 之后干净应用。
- `copts.bzl` 的 `BASE_FLAGS` 硬编码 `-DHAVE_SSE42`/`-msse4.2`，aarch64 下会编译失败；构建前统一删除（同时删除 `-momit-leaf-frame-pointer` 与 `-Werror`），x86_64 走通用 C 路径功能等价。
- openEuler 24.03-LTS-SP4 的 dnf 包名是 `uuid-devel`，没有 `libuuid-devel`；`libfiu` 不在仓库中，但 curvebs 运行目标不需要它（仅测试目标 `leader_election_for_test` 引用）。
- 直接 `bazel build //src/mds/main:curvemds //src/chunkserver:chunkserver //src/snapshotcloneserver:snapshotcloneserver //src/tools:{curve_tool,curve_chunkserver_tool,curve_format}` 可避开 tools-v2、musl-gcc 与 Go 模块拉取；`curve_ops_tool version` 会直接打印 `-DCURVEVERSION` 注入的版本，可用于镜像版本校验。
- 仓库当前仍无 `tests/test.sh`（Harness test.missing），本阶段输出契约不含测试脚本；镜像已内置 `curve_ops_tool version` 作为可验证入口。
<!-- /oe-app-note:auto -->
