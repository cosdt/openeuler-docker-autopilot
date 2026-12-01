<!-- oe-app-note:auto:2.15.0/24.03-lts-sp4 -->
## 自动沉淀：2.15.0 / 24.03-lts-sp4

torch-tensorrt 2.15.0 为 binary wheel（x86_64: manylinux_2_28；aarch64: manylinux_2_39），requires_python>=3.11，硬依赖 torch>=2.15.0,<2.16.0 与 tensorrt-cu13（x86_64）/ tensorrt（aarch64），完整 pip 安装约拉取 5GB（torch+nvidia CUDA+tensorrt-cu13-libs 约 3.8GB）。openEuler 24.03-lts-sp4 自带 python3 3.11/glibc 2.38，x86_64 可直接安装并通过 import 校验；aarch64 仅提供 manylinux_2_39 wheel（需 glibc>=2.39），在 glibc 2.38 上可能因平台标签不匹配安装失败，需 glibc 升级或源码构建。另：本环境 pypi.tuna.tsinghua.edu.cn 对 simple 索引返回 403，构建时建议直接用 PyPI 默认源，避免清华镜像。
<!-- /oe-app-note:auto -->
