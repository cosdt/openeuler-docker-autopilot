<!-- oe-app-note:auto:2.4.2/24.03-lts-sp4 -->
## 自动沉淀：2.4.2 / 24.03-lts-sp4

containerd 官方 release 同时提供 containerd-<ver>-linux-arm64.tar.gz 与 amd64 包，名称与 Docker 的 TARGETARCH 完全一致，可直接用 ${TARGETARCH} 下载而无需架构分支。该镜像只需 wget+tar，不需要 dnf update；在 aarch64 容器中 wget 下载约 31MB、解压约 1 秒。除 bin/containerd 外还会解出 ctr、containerd-shim-runc-v2、containerd-stress。
<!-- /oe-app-note:auto -->
