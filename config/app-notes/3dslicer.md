<!-- oe-app-note:auto:5.12.4/24.03-lts-sp4 -->
## 自动沉淀：5.12.4 / 24.03-lts-sp4

3dslicer 5.12.4 修复要点：
- Slicer v5.12.4 的 SuperBuild/External_CTKAppLauncherLib.cmake 固定 AppLauncher 提交 `a37ad37c06e6fb4fc203434787f8bbffb52749bb`，独立构建启动器时应固定到同一提交；上游 External_CTKAPPLAUNCHER.cmake 声明的启动器版本为 0.1.34。
- openEuler 24.03-LTS-SP4 OS 仓库的 tbb-devel 2021.11.0 提供 `/usr/lib64/cmake/TBB/TBBConfig.cmake`；build-Slicer.sh 硬编码 `$script_dir/tbb-install/lib64/cmake/TBB`，在 Dockerfile 中把 `/opt/tbb-install/lib64` 符号链接到 `/usr/lib64` 即可复用系统 TBB，无需改构建脚本。
- openEuler 24.03-LTS-SP4 OS 仓库只有 python3-3.11.6，而 Slicer 5.12.4 的 superbuild 固定 Python 3.12.10，因此镜像内 Python 由 Slicer 源码构建属于运行时策略允许的例外。
- 仓库仍缺少 tests/test.sh；建议后续补充基于 `cd /opt/Slicer-Release/Slicer-build && QT_QPA_PLATFORM=offscreen ./Slicer --version` 的版本测试。
<!-- /oe-app-note:auto -->
