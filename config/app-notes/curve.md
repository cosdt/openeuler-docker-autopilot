<!-- oe-app-note:auto:2.6.0/24.03-lts-sp4 -->
## 自动沉淀：2.6.0 / 24.03-lts-sp4

## curve 2.6.0 修复补充

- v2.6.0-latest 源码本身未合入 ARM 支持，aarch64 需沿用上游 arm64 分支的 brpc/braft 编译兼容补丁，并在 `copts.bzl` 去掉 `-DHAVE_SSE42`/`-msse4.2`；这些只改构建兼容，主源码仍固定为 `v2.6.0-latest`(0897e58)。
- v2.6.0 的 `mk-tar.sh` 已过时：`only=src/*` 不会构建 `//tools:curvefsTool`，且版本从 tag 解析容易回落。改用 `util/build.sh` 限定 `src/tools/nebd/nbd` 目标后 `make install`，避免 9.9.9 版本问题。
- openEuler 24.03 默认 gcc12，需保留上游 GCC11+ 的 `fix-gcc11.patch` 并移除 `-Werror`；`thirdparties/etcdclient/Makefile` 的 `go1.12.8.linux-amd64` 需按 `uname -m` 替换。
<!-- /oe-app-note:auto -->
