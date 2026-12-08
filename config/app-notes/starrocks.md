<!-- oe-app-note:auto:4.2.0/24.03-lts-sp4 -->
## 自动沉淀：4.2.0 / 24.03-lts-sp4

## StarRocks 4.2.0 升级经验
- `releases.starrocks.io/starrocks/StarRocks-4.2.0-centos-*.tar.gz` 为 403，但同版本 **ubuntu** 变体 amd64/arm64 均存在（约 2.46GB），新版本若 centos 缺档优先试 `-ubuntu-${TARGETARCH}`。
- 上游 tag 4.2.0 的 `docker/dockerfiles/fe/fe-ubuntu.Dockerfile` 已改用 openjdk-21，openEuler 24.03-lts-sp4 仓库有 `java-21-openjdk 21.0.13`，可直接 dnf 安装，`JAVA_HOME=/usr/lib/jvm/jre-21-openjdk`。
- ubuntu 制品含 BE（Ubuntu 24.04 glibc 构建）但本镜像只跑 FE（Java），不受影响；FE 启动后 `/api/health` 返回 status OK。
- 下载约 2.5GB、解压约 5GB，构建需预留磁盘。
<!-- /oe-app-note:auto -->
