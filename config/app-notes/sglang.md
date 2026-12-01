<!-- oe-app-note:auto:1.0.0/24.03-lts-sp4 -->
## 自动沉淀：1.0.0 / 24.03-lts-sp4

sglang 1.0.0 起 PyPI 提供 manylinux_2_34 的 cp311/cp312/cp313 wheel（x86_64 与 aarch64 双架构），`pip install sglang==1.0.0` 即可 binary 安装，无需源码编译 Rust 扩展。该版本硬依赖 CUDA 13（torch==2.14.1、cuda-python>=13.0、flashinfer_python[cu13]、nvshmem4py-cu13、sglang-kernel 等），镜像体积膨胀至约 14GB，CPU-only 宿主机只能跑到 `--help` 与基本 import，真正推理仍需 NVIDIA GPU。openEuler 24.03-lts-sp4 自带 python3.11（满足 >=3.11）、glibc 2.38（满足 manylinux_2_34），无需源码编译解释器。`python3 -m sglang.launch_server` 仍可用，但上游已把 `sglang serve` 作为推荐入口。
<!-- /oe-app-note:auto -->
