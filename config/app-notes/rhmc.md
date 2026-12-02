<!-- oe-app-note:auto:1.2.0/24.03-lts-sp4 -->
## 自动沉淀：1.2.0 / 24.03-lts-sp4

SIMULATeQCD v1.2.0 的 CMakeLists 用 -arch=sm_${ARCHITECTURE} 只生成实架构 SASS，仅改 ARCHITECTURE=80 仍无法覆盖 Hopper；将 nvcc 参数替换为同时生成 code=sm_80 与 code=compute_80，可在 Ampere 直接执行并把 compute_80 PTX 前向 JIT 到 sm_90+。CUDA 12.8.1 runfile 的 md5：x86_64 e281945bf4ea42788db29457ebc1e6ae，sbsa 54ca506e9a2aac0ef9ca2a7640dd107d；rhmc 产物在 build 目录的 applications/ 下。
<!-- /oe-app-note:auto -->
