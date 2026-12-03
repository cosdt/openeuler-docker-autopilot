<!-- oe-app-note:auto:2.4.2/24.03-lts-sp4 -->
## 自动沉淀：2.4.2 / 24.03-lts-sp4

containerd 官方 release 同时提供 containerd-<ver>-linux-arm64.tar.gz 与 amd64 包，名称与 Docker 的 TARGETARCH 完全一致，可直接用 ${TARGETARCH} 下载而无需架构分支。该镜像只需 wget+tar，不需要 dnf update；在 aarch64 容器中 wget 下载约 31MB、解压约 1 秒。除 bin/containerd 外还会解出 ctr、containerd-shim-runc-v2、containerd-stress。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:2.4.3/24.03-lts-sp4 -->
## 自动沉淀：2.4.3 / 24.03-lts-sp4

containerd 官方 release 同时提供 arm64/amd64 的 `containerd-<ver>-linux-<arch>.tar.gz`，解压后统一为 `bin/{containerd,containerd-shim-runc-v2,ctr,containerd-stress}`，版本升级一般只需改 VERSION。TARGETARCH 由 BuildKit 自动注入（arm64/amd64），保持双架构同源即可；在普通 `docker run` 手工重放时需显式传 `TARGETARCH=arm64` 否则 URL 会缺失架构段。升级后可用 `containerd --version` / `ctr --version` 校验实际版本。
<!-- /oe-app-note:auto -->
