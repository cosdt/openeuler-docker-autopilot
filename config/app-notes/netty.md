<!-- oe-app-note:auto:4.2.22/24.03-lts-sp4 -->
## 自动沉淀：4.2.22 / 24.03-lts-sp4

- 该演示镜像不编译 Netty 源码，而是通过 Maven 从中央仓库拉取 `io.netty:netty-all:${NETTY_VERSION}`；升级只需改 `ARG VERSION`，pom 会自动注入 `.Final`。
- 4.2.22.Final 的 netty-all 已存在于 Maven Central，构建约 15s，shade 打包告警（多个 native classifier jar 资源重叠）可忽略。
- openEuler 24.03-lts-sp4 用 dnf 安装 java-17-openjdk/wget/gettext 即可，无需 dnf update；Maven 3.9.14 从华为云镜像下载稳定可用。
<!-- /oe-app-note:auto -->
