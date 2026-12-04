<!-- oe-app-note:auto:5.0.0/24.03-lts-sp4 -->
## 自动沉淀：5.0.0 / 24.03-lts-sp4

- 5.0.0 源码 tarball 仍在 https://www.wireshark.org/download/src/all-versions/ 下，版本切换只需改 `VERSION`。
- 5.0.0 的 CMake 要求 Python3 >= 3.9，openEuler 24.03-lts-sp4 基础镜像自带 Python 3.11.6，无需额外安装。
- 仅构建 tshark 时 `-DBUILD_wireshark=OFF -DBUILD_tshark=ON -DENABLE_CAP=ON` 在 5.0.0 保持不变。
- 只安装运行时 `libcap`（未装 libcap-devel）时 CMake 将 CAP 列为 optional not found，但显式 `setcap cap_net_raw,cap_net_admin=eip` 仍生效，dumpcap 权限正常。
- 旧 Dockerfile 的 `dnf update -y` 可安全去掉，24.03-lts-sp4 仓库直接 `dnf install` 即满足 5.0.0 依赖。
<!-- /oe-app-note:auto -->
