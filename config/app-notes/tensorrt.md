<!-- oe-app-note:auto:2.15.0/24.03-lts-sp4 -->
## 自动沉淀：2.15.0 / 24.03-lts-sp4

AI/tensorrt 目录实际安装 PyPI 包 torch-tensorrt（模块 torch_tensorrt），其版本号与底层 NVIDIA TensorRT Python 包（tensorrt/tensorrt-cu13，11.x）不同，版本断言必须 import torch_tensorrt 取 __version__ 而非 import tensorrt。两架构均走 pip 预编译 wheel（binary）；aarch64 需先装 gcc-toolset-14-libstdc++ 并将 libstdc++.so.6.0.33 软链到 /lib64 以解决 GLIBCXX。CPU-only 环境导入会打印 CUDA device 警告，属无害。镜像约 6.9GB，pip 安装约 5 分钟。
<!-- /oe-app-note:auto -->
