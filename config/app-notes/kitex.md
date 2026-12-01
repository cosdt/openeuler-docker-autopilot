<!-- oe-app-note:auto:0.16.4/24.03-lts-sp4 -->
## 自动沉淀：0.16.4 / 24.03-lts-sp4

kitex 工具链用固定 Go 版本（1.21.13）即可覆盖 go.mod `go 1.20` 与 CI 1.21~1.26 矩阵，无需升级 Go。构建命令为 `go build -ldflags="-s -w" -o /usr/local/bin/kitex ./tool/cmd/kitex/`，CGO_ENABLED=0 下 amd64/arm64 源码与交叉编译均可成功。已知坑：上游 v0.16.4 tag 的 version.go 漏改版本号（仍为 v0.16.3），导致构建出的工具 `kitex --version` 打印 v0.16.3，属上游缺陷、不影响源码为 v0.16.4 的事实，后续升级时不要据此误判版本未升级或去改源码。
<!-- /oe-app-note:auto -->
