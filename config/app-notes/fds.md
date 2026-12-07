<!-- oe-app-note:auto:6.11.2/24.03-lts-sp4 -->
## 自动沉淀：6.11.2 / 24.03-lts-sp4

- openEuler 24.03-LTS-SP4 的 OS/everything 仓库已提供 cmake 3.31.12（x86_64 与 aarch64 均是），满足 FDS 的 cmake_minimum_required(VERSION 3.24)，无需再通过 pip 安装 cmake。
- FDS 通过 FetchContent 以 BUILD_SHARED_LIBS=ON 构建 SUNDIALS，`cmake --install` 会同时安装子项目的共享库；运行镜像应把安装前缀下的 lib/lib64（如 /opt/fds/lib、/opt/fds/lib64）加入 LD_LIBRARY_PATH，否则安装后的 fds 可能找不到 libsundials。
<!-- /oe-app-note:auto -->
