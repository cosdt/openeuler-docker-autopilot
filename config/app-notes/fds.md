<!-- oe-app-note:auto:6.11.2/24.03-lts-sp4 -->
## 自动沉淀：6.11.2 / 24.03-lts-sp4

- FDS 6.11.2 的版本入口是 `fds -v`（Source/main.f90 在 MPI 初始化前调用 VERSION_INFO），无参数 `fds` 也会打印版本横幅后退出，可作为镜像验证命令。
- 移除 GIT_* 覆盖后，CMake 在 detached HEAD 下会生成形如 `FDS-6.11.2-0-g8e4c2c4-HEAD` 的真实修订串；`-HEAD` 是上游 CMake 拼接 GIT_BRANCH 的结果，不再包含伪造 hash/日期。
- HYPRE 3.0.0 与 SUNDIALS 7.5.0 的 CMake 配置未发现 Python 构建依赖，移除 python3-pip 不影响 FDS 源码构建。
- 仓库当前没有 tests/test.sh，且本次交付契约只允许 Dockerfile 与 doc/image-info.yml，无法在本产物中补充测试脚本；L1 证据缺失时以 FDS-6.11.2 tag 解引用的 commit 8e4c2c4 为准。
<!-- /oe-app-note:auto -->
