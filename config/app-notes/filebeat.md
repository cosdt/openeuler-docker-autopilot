<!-- oe-app-note:auto:9.5.7/24.03-lts-sp4 -->
## 自动沉淀：9.5.7 / 24.03-lts-sp4

filebeat(beats) 9.x 构建依赖固定 Go 工具链版本，需以 v<tag> 的 .go-version/go.mod 的 go 指令为准（9.5.7 为 1.26.10）；构建入口仍是 filebeat/Makefile 默认目标 `${BEAT_NAME}`，实际执行 `go build $(GOBUILD_FLAGS)`，无需 mage。产物为动态链接二进制（依赖 glibc/libresolv），最终阶段复制到 openeuler 基础镜像即可运行。aarch64 上 16 核编译约 110s，二进制约 182MB。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:9.6.0/24.03-lts-sp4 -->
## 自动沉淀：9.6.0 / 24.03-lts-sp4

- 9.6.0 起 beats 根 `.go-version`/`go.mod` 要求 **Go 1.27.4**（9.5.7 为 1.26.10）；升级时以固定 tag 的根 `.go-version` 为准，`filebeat/.go-version` 仍不存在。
- 构建入口未变：`cd filebeat && make -j` 即默认目标 `go build`，无需 mage；x86_64 上约 65s 完成，二进制约 141MB（比 9.5.7 更小）。
- go.dev 同时提供 linux-amd64/arm64 的 1.27.4 包，双架构走同一 `TARGETARCH` 分支即可，无需源码补丁。
<!-- /oe-app-note:auto -->
