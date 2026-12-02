<!-- oe-app-note:auto:12.1.16/24.03-lts-sp4 -->
## 自动沉淀：12.1.16 / 24.03-lts-sp4

Jetty 新版本 tag 可能先于 Maven Central 制品发布：升级前先探测 jetty-home-$VERSION.tar.gz，404 时改从 codeload 的固定 tag 源码构建。源码构建需 Maven >= 3.9.12（jetty-modify-sources-maven-plugin 强制），tarball 无 .git 时需 -Dmaven.buildNumber.skip=true（VERSION.txt 为静态文件，版本测试仍可识别）。`mvn -pl jetty-home -am package` 在 openEuler 24.03 上约 2 分钟，产物为 jetty-home/target/jetty-home-$VERSION.tar.gz。
<!-- /oe-app-note:auto -->
