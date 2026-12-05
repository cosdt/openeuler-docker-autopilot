<!-- oe-app-note:auto:6.18.2/24.03-lts-sp4 -->
## 自动沉淀：6.18.2 / 24.03-lts-sp4

## 源码安装的系统目录布局

- libfastcommon V1.0.89 与 libserverframe V1.2.16 的 `make.sh install` 均以 `TARGET_PREFIX=/usr` 安装：头文件落到 `/usr/include/fastcommon` 与 `/usr/include/sf`，库落到 `/usr/lib64`，因此无需 dnf 的 `*-devel` 包，也不会与 EPOL 旧版混装。
- `make.sh` 内部调用 `make`，基础镜像不保证自带，需显式 `dnf install make`。
<!-- /oe-app-note:auto -->
