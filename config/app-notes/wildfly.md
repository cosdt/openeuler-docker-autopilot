<!-- oe-app-note:auto:42.0.1/24.03-lts-sp4 -->
## 自动沉淀：42.0.1 / 24.03-lts-sp4

WildFly 上游 release 产物命名规则为 wildfly-<VERSION>.Final.tar.gz，<VERSION> 不含 .Final，升级时仅需改 VERSION 参数；42.x 系列仍用 Java 17 运行。openEuler 24.03-lts-sp4 dnf 可直接装 java-17-openjdk，无需源码构建。启动约 10s 内完成，健康检查可用 curl :8080。
<!-- /oe-app-note:auto -->
