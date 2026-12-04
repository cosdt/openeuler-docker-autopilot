<!-- oe-app-note:auto:0.4.1/24.03-lts-sp4 -->
## 自动沉淀：0.4.1 / 24.03-lts-sp4

本应用通过下载 go1.21.13 预编译二进制 tarball（golang.google.cn）作为构建工具链，且构建后未删除 /usr/local/go，导致最终镜像保留完整 Go 工具链（运行期不依赖）。后续如需瘦身，可改用 dnf 安装 openEuler 的 golang 包，或在构建完成后 rm -rf /usr/local/go（服务二进制已装至 /usr/local/bin）；同时 frontend 的 config.json 必须运行时挂载，否则默认 CMD 立即 panic。
<!-- /oe-app-note:auto -->
