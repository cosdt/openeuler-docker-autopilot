<!-- oe-app-note:auto:5.1.0/24.03-lts-sp4 -->
## 自动沉淀：5.1.0 / 24.03-lts-sp4

## dl-poly 5.1.0 补充
- GitHub tag `5.1.0` 归档 tarball 经 codeload 下载两次哈希稳定：`sha256=6a916dfb854a859b1efa415d2f216a723748fdf0c5af4ecb0c14121fbd34cb16`，可在 Dockerfile 中固定做完整性校验。
- 上游 `cmake/DLPOLYBuildOptions.cmake` 的并行开关确为 `WITH_MPI`（默认 ON），`EXECUTABLE_OUTPUT_PATH=${PROJECT_BINARY_DIR}/${CMAKE_INSTALL_BINDIR}`，产物位于 `build/bin/DLPOLY.Z`，整体复制 `build` 到 `/opt/dl-poly` 后路径成立。
- 构建阶段去掉 `dnf update -y` 即可，`dnf install` 使用当前元数据安装，避免基础仓库漂移导致的不可复现。
<!-- /oe-app-note:auto -->
