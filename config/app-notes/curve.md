<!-- oe-app-note:auto:2.6.0/24.03-lts-sp4 -->
## 自动沉淀：2.6.0 / 24.03-lts-sp4

## 自动沉淀：2.6.0 / 24.03-lts-sp4 补充

- openEuler 24.03-LTS-SP4 的 git 2.54 在 detached HEAD 时执行 `git status` 只输出 `Not currently on any branch.`，不再包含 `HEAD detached at`；curve 的 `util/build.sh` 版本解析会回落。应改用 `git describe --tags --exact-match --match "v<VERSION>" HEAD`。
- `mk-tar.sh` / `make build only=src/*` 不会构建 `//tools:curvefsTool`，但 `make install stor=bs only=*` 需要它；安装前需单独 `bazel build --config=gcc7-later //tools:curvefsTool`。
- brpc 的 GCC 11+ 修复只存在于 arm64 分支 commit b71f944 的 `thirdparties/brpc/fix-gcc11.patch`，但作用于与 v2.6.0 相同的 brpc commit 1b9e006，可直接下载后加入 WORKSPACE patches。
- 在 v2.6.0-latest 的 commit 上本地创建 `v2.6.0` tag 再检出，可使上游按 tag 解析的版本号输出为 2.6.0（v2.6.0-latest 只是该版本的别名）。
- openEuler 24.03-LTS-SP4 仓库提供 etcd 3.4.14、golang 1.21.4、protobuf-compiler 25.1、musl-gcc/musl-libc-static；bazel 仅 5.3.0，需下载 4.2.2 对应架构二进制。
<!-- /oe-app-note:auto -->
