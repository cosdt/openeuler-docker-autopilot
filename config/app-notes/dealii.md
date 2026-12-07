<!-- oe-app-note:auto:9.8.0/24.03-lts-sp4 -->
## 自动沉淀：9.8.0 / 24.03-lts-sp4

deal.II 源码在安装目录 `include/deal.II/base/config.h` 中提供 `DEAL_II_PACKAGE_VERSION` 宏，是可靠的包元数据版本源，可据此做精确版本断言；9.8.0 与 9.7.1 的 Dockerfile 仅 `ARG VERSION` 不同，构建参数与依赖（openmpi/openblas/lapack/zlib）可整体复用。
<!-- /oe-app-note:auto -->
