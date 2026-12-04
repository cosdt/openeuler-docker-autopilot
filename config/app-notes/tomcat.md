<!-- oe-app-note:auto:11.0.30/24.03-lts-sp4 -->
## 自动沉淀：11.0.30 / 24.03-lts-sp4

Tomcat 用 `ant` 默认 deploy 目标构建即可，产物在 `output/build`。openEuler 的 `ant` 包会带入系统 Java；必须通过 ENV 把自装 JDK 17 的 bin 前置，否则功能测试可能解析到系统旧 JDK 并报 UnsupportedClassVersionError。
<!-- /oe-app-note:auto -->
