<!-- oe-app-note:auto:5.1.0/24.03-lts-sp4 -->
## 自动沉淀：5.1.0 / 24.03-lts-sp4

DL_POLY 运行期除 openmpi 外还需 libgfortran（gfortran 编译产物），建议 final 阶段显式安装 `libgfortran` 而非依赖传递依赖；同时 fallback 测试脚本需要 EXPECTED_VERSION 环境变量，usage 中演示运行 tests/test.sh 时应带上 `-e EXPECTED_VERSION=5.1.0`。
<!-- /oe-app-note:auto -->
