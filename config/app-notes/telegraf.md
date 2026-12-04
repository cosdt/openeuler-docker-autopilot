<!-- oe-app-note:auto:1.40.4/24.03-lts-sp4 -->
## 自动沉淀：1.40.4 / 24.03-lts-sp4

telegraf 升级只依赖 influxdata stable RPM：https://repos.influxdata.com/stable/${BUILDARCH}/main/telegraf-${VERSION}-1.${BUILDARCH}.rpm，x86_64/aarch64 均有对应包，无需源码编译。预先 COPY 的 telegraf.conf 会导致 RPM 将同路径配置写成 telegraf.conf.rpmnew（原文件保留，不影响运行）。
<!-- /oe-app-note:auto -->
