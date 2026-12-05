<!-- oe-app-note:auto:1.2.0/24.03-lts-sp4 -->
## 自动沉淀：1.2.0 / 24.03-lts-sp4

## 本次修复新增经验：rhmc 1.2.0 / 24.03-lts-sp4

- 上游 `rhmc` 没有 `--version`/`--help`，默认读取 `../parameter/tests/rhmcTest.param`；把参数文件作为 `argv[1]` 传入时，`RationalCoeff::readfile` 也会使用同一个 `argv[1]`，会去解析参数文件并报错。镜像内应不带参数运行 `./applications/rhmc`（从 build 目录或 `run` 子目录运行，保证 `../parameter` 存在）。
- 修复 CUDA 前向兼容时不要只改 `ARCHITECTURE`：删除上游 CMakeLists 注入的 `-arch=sm_${ARCHITECTURE}`，让 `CMAKE_CUDA_ARCHITECTURES` 默认同时生成 real+virtual（sm_70 SASS + compute_70 PTX），可在 Ampere/Hopper 上 JIT，同时避免 `-arch` 与 `--generate-code` 混用。
- 构建产物位于 `build/applications/rhmc`，需要在 Dockerfile 中设置 WORKDIR/CMD，或让测试脚本使用该完整路径。
<!-- /oe-app-note:auto -->
