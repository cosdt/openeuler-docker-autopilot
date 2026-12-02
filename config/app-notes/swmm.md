<!-- oe-app-note:auto:5.2.4/24.03-lts-sp4 -->
## 自动沉淀：5.2.4 / 24.03-lts-sp4

## SWMM 5.2.4 构建要点
- 上游顶层 `CMakeLists.txt` 在未指定前缀时把 `CMAKE_INSTALL_PREFIX` 设为 `${CMAKE_BINARY_DIR}/install`；`src/run` 与 `src/solver` 把 `runswmm`、`libswmm5.so` 都装到 `<build>/install/bin`。执行 `make install` 后删除 build 目录会丢失全部产物。
- 安装目录非标准位置且未设置 RPATH，运行 `runswmm` 需 `LD_LIBRARY_PATH=<prefix>/bin`，或安装时指定前缀并配置 rpath。
- 验证命令：`runswmm --version` 应输出 `5.2.4`；建议再用一个 `.inp` 示例跑真实模拟。
<!-- /oe-app-note:auto -->
