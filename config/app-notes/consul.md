<!-- oe-app-note:auto:2.1.1/24.03-lts-sp4 -->
## 自动沉淀：2.1.1 / 24.03-lts-sp4

consul 2.1.x 起 upstream 在 go.mod/.go-version 中锁定 Go 1.26.x，而 openEuler 24.03 仓库 golang 只有 1.24.x，无法用 dnf 工具链编译，必须下载 go.dev 官方 go1.26.11 工具链（amd64/arm64 tarball 均存在）。上游 Makefile 用 `CGO_ENABLED=0 go build`，产物为静态 ELF，不依赖运行态 glibc/gcc。构建需访问 proxy.golang.org 下载大量依赖，全量 build 在容器内约 70s。后续升级若 go.mod 继续抬高，只需同步改 GO_VERSION 的 ARG，无需回到 dnf golang。
<!-- /oe-app-note:auto -->
