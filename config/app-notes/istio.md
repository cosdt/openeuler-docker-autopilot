<!-- oe-app-note:auto:1.32.1/24.03-lts-sp4 -->
## 自动沉淀：1.32.1 / 24.03-lts-sp4

istio 升级只需同步 VERSION；上游 release 同时提供 linux-amd64 与 linux-arm64 的 istio-<ver>-linux-<arch>.tar.gz，Dockerfile 用 TARGETARCH 拼接即可双架构同源。解压时 --strip-components=1 去掉 istio-<ver>/ 顶层目录，二进制位于 /usr/local/istio/bin/istioctl。验证命令 `istioctl version --remote=false` 在无集群时正常只输出 client version。
<!-- /oe-app-note:auto -->
