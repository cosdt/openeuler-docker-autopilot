<!-- oe-app-note:auto:2.5.4/24.03-lts-sp4 -->
## 自动沉淀：2.5.4 / 24.03-lts-sp4

QDK 实际构建只依赖 gcc/make 编译 src/qpkg_encrypt.c，src 在各版本间基本不变，升级通常只需改 VERSION 与克隆分支。安装需把 shared 复制到 /usr/share/QDK，并将 qdk.conf 第 2 行（自动推导 QDK_PATH_P 的行）替换为 QDK_PATH_P=/usr/share，使 QDK_PATH=${QDK_PATH_P}/QDK。上游 release 只提供 .deb（amd64/arm64/armhf），基于 Debian 打包，openEuler 下用源码构建更稳且双架构同源。qbuild 自 2.5.4 起优先使用 python3，但核心 C 程序构建不需要 Python。
<!-- /oe-app-note:auto -->
