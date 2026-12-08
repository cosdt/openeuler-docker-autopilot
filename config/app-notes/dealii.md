<!-- oe-app-note:auto:9.8.0/24.03-lts-sp4 -->
## 自动沉淀：9.8.0 / 24.03-lts-sp4

doc/image-info.yml 的 usage 应与 tests/test.sh 实际调用的命令保持一致；deal.II 测试脚本用 ldd 校验 libdeal_II.so 的 MPI 与未解析依赖，并同时检查 lib 和 lib64 目录，usage 验证示例需覆盖该命令。
<!-- /oe-app-note:auto -->
