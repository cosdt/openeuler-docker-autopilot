<!-- oe-app-note:auto:2.3.1/24.03-lts-sp4 -->
## 自动沉淀：2.3.1 / 24.03-lts-sp4

- 2.3.1 与 2.3.0 的镜像构建方式一致：仍为 `flink-<ver>-bin-scala_2.12.tgz`，官方 flink-docker 2.3 线复用同一 `docker-entrypoint.sh` 与 `config-parser-utils.sh -repKV/-rmKV` 绑定地址重写，无需新增编译/预热步骤。
- 二进制包约 601MB，`FLINK_TGZ_URL` 用 `${VERSION}` 拼接即可，dlcdn.apache.org 与 archive.apache.org 均有 2.3.1 产物。
- openEuler 上 jemalloc 位于 `/usr/lib64/libjemalloc.so.2`；gosu 资源名用 `arm64`/`amd64`（由 `TARGETARCH` 提供），不要用 `uname -m`。
- `config-parser-utils.sh` 依赖 `FLINK_HOME` 环境变量，重放/运行入口时须显式设置，否则会报 `/bin/config-parser-utils.sh` 找不到。
<!-- /oe-app-note:auto -->
