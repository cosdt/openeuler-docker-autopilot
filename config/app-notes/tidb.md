<!-- oe-app-note:auto:26.9.0/24.03-lts-sp4 -->
## 自动沉淀：26.9.0 / 24.03-lts-sp4

- TiDB 新版构建所需的 Go 版本以 tag 下 `go.mod` 的 `go` 指令为准（本次 26.9.0 要求 1.25.14），旧版 Go 无法编译，升级时必须同步替换 Go 下载版本。
- `make server` 仍是有效的构建入口，仅依赖 `make gcc git` + Go；无需 Bazel。
- 产物 `bin/tidb-server` 为动态链接，运行期只依赖 glibc/libresolv，`openeuler/distroless-base:2.38-oe2403lts` 可直接运行。
- Go 下载地址使用 `${TARGETARCH}` 即可同时覆盖 amd64/arm64，无需架构分支。
<!-- /oe-app-note:auto -->
