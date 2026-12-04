<!-- oe-app-note:auto:2.22.0/24.03-lts-sp4 -->
## 自动沉淀：2.22.0 / 24.03-lts-sp4

tensorflow 在 PyPI 直接提供 aarch64 的 manylinux_2_27 wheel（本次为 tensorflow-2.22.0-cp311-cp311-manylinux_2_27_aarch64.whl，约 304MB），无需源码编译 Bazel；openEuler 24.03-lts-sp4 的 glibc 2.38 满足 manylinux_2_27 要求，pip3 安装 python3-pip 后即可直接装 tensorflow。构建耗时约 90s（下载 304MB wheel + 依赖），安装后 import 与运算均正常，注意 pip 以 root 运行会告警但不影响功能。
<!-- /oe-app-note:auto -->
