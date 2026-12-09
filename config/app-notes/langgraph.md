<!-- oe-app-note:auto:1.2.25/24.03-lts-sp4 -->
## 自动沉淀：1.2.25 / 24.03-lts-sp4

pip 安装类应用升级到刚发布的新版本时，国内镜像（tuna/aliyun）可能尚未同步新版本导致 No matching distribution found；应优先使用官方 https://pypi.org/simple 作为索引，不要依赖镜像回退。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:1.3.0/24.03-lts-sp4 -->
## 自动沉淀：1.3.0 / 24.03-lts-sp4

langgraph 1.3.0 要求 Python >=3.11；openEuler 24.03-lts-sp4 自带 Python 3.11.6，dnf 安装 python3-pip 即可满足，无需额外系统依赖或源码编译。其依赖在 PyPI 均提供 manylinux aarch64 wheel / 纯 Python 包，x86_64 与 aarch64 可用同一 pip 安装步骤。
<!-- /oe-app-note:auto -->
