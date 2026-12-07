<!-- oe-app-note:auto:0.42.1/24.03-lts-sp4 -->
## 自动沉淀：0.42.1 / 24.03-lts-sp4

PyPI `lancedb==0.42.1` 提供 `cp311-abi3` 的 `manylinux_2_28_aarch64` / `manylinux_2_28_x86_64` wheel，`requires_python>=3.11`，openEuler 24.03-LTS-SP4 的 python3(3.11) 可直接双架构 pip 安装。注意 x86_64 默认 wheel 以 Haswell(AVX2+FMA+F16C) 为目标，Pre-Haswell 机器执行 `import lancedb` 会触发 Illegal instruction，此类环境应改用 `lancedb-compat`；aarch64 无此问题。
<!-- /oe-app-note:auto -->
