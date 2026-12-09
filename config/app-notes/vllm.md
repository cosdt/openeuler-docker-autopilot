<!-- oe-app-note:auto:0.35.0/24.03-lts-sp4 -->
## 自动沉淀：0.35.0 / 24.03-lts-sp4

## vllm 升级可复用经验

- openEuler 24.03 全系 glibc 2.38，vllm 发布的 `+cpu-...-manylinux_2_39` 轮子无法 pip 安装（要求 glibc>=2.39）；`manylinux_2_28` 轮子是 CUDA 构建，不适合 CPU 镜像。因此 CPU 镜像必须走源码构建。
- CPU 源码构建会由 CMake FetchContent 下载并编译 oneDNN（约 510 个 ninja 目标），随后编译 `_C`/`_C_AVX512`/`_C_AVX2`；`MAX_JOBS=4` 下整包约 15 分钟、峰值磁盘约数 GB。
- Rust 前端（vllm-rs）通过 `tools/build_rust.py` 以 optional 方式构建，镜像未装 cargo 时会被跳过，`setup.py bdist_wheel` 仍成功，OpenAI API server 正常；无需额外安装 rust/cargo。
- PyTorch CPU index 已提供 aarch64 的 torch/torchvision/torchaudio/torchcodec `manylinux_2_28` 轮子，`requirements/cpu.txt` 可在 aarch64 正常解析。
- csrc/cpu/mla_decode.cpp 的旧 x86_64 AVX512BF16 问题在 v0.34/v0.35 已上游修复（0.16 时代的内联 patch 应删除），无需再打补丁。
<!-- /oe-app-note:auto -->
