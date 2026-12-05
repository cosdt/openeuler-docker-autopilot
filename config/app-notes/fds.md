<!-- oe-app-note:auto:6.11.2/24.03-lts-sp4 -->
## 自动沉淀：6.11.2 / 24.03-lts-sp4

FDS 运行时阶段需显式安装 `libgfortran`（openEuler 24.03 仓库包名即 `libgfortran`），不能假定 openmpi 会传递该依赖；FDS 由 gfortran 构建，缺该库会导致最终镜像内 fds 加载失败。构建阶段 CMake 的 HYPRE/SUNDIALS FetchContent 仅依赖 git/cmake/gfortran，无需 python3-pip。
<!-- /oe-app-note:auto -->
