<!-- oe-app-note:auto:2.16.0/24.03-lts-sp4 -->
## 自动沉淀：2.16.0 / 24.03-lts-sp4

Harbor 2.16.0 的 Go 要求从 1.26.x 升到 1.27.3（src/go.mod `go 1.27.3`，Makefile `GOBUILDIMAGE=golang:1.27.3`）。以 GOTOOLCHAIN=local 时 Go 版本必须严格对齐该 go 指令，否则 `go build` 会因 toolchain 不匹配失败。swagger 仍为 v0.33.1，swagger generate 与 harbor_core 的 ldflags/GitCommit/ReleaseVersion 构建命令均未变。本容器是精简单进程 harbor_core 部署，与上游 harbor-offline-installer（全栈多容器）不是同一种形态，本次继续采用源码编译 `src/core` 产出 harbor_core 的方式。构建产物约 73MB，全程（含 go/swagger/克隆依赖）约 2-3 分钟。
<!-- /oe-app-note:auto -->
