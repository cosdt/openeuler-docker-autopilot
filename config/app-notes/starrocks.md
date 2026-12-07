<!-- oe-app-note:auto:4.2.0/24.03-lts-sp4 -->
## 自动沉淀：4.2.0 / 24.03-lts-sp4

- 该应用升级前先查 `https://download.starrocks.io/en-US/download/releases?os=` 是否有目标版本制品；目前 API/S3 最高为 4.1.8，`4.2.0` tag 存在但无二进制，直接改版本号会在 wget 处 403。
- 制品名用 Docker 的 `TARGETARCH`（`amd64`/`arm64`），不是 `uname -m` 的 `aarch64`；4.1.8 已验证 `centos-amd64`/`centos-arm64` 均存在。
- StarRocks 4.x FE 运行时用 `java-17-openjdk` 即可（4.2 构建文档仍是 openjdk-17，env.sh/fe.conf 要求 JDK>=11）；`util-linux` 提供 start 脚本依赖的 getopt。
- 无需 `dnf update`，基础镜像上直接 `dnf install` 可成功；FE 启动后 `/api/health` 很快返回 status OK。
<!-- /oe-app-note:auto -->
