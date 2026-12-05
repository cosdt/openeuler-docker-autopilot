<!-- oe-app-note:auto:6.0.1/24.03-lts-sp4 -->
## 自动沉淀：6.0.1 / 24.03-lts-sp4

- Seurat 6.0.1 的 `DESCRIPTION` 新增 `Imports: pls`（5.5.1 无该依赖）；仅用 conda-forge `r-seurat=5.5.1` 建环境后源码安装 6.0.1 会因缺少 `pls` 失败，需在同一次 `conda create` 中加入 `r-pls`（另显式加 `r-uwot`/`r-sctransform`/`r-rcpphnsw` 以匹配 6.0.1 版本下限）。
- icebert/pblat-cluster tag 1.1 的 `htslib/Makefile` 不含 `x86_64` 字样，原 `sed 's/x86_64/aarch64/g' htslib/Makefile` 实为空操作；真正生效的 ARM 适配只有顶层 `Makefile` 的 `MACHTYPE=x86_64`，提取 patch 时只需改这一处。
- `HPC/seurat/tests/test.sh` 校验的是 pblat（`test_binary`/`test_usage`/`test_alignment`），并非 Seurat；只装 Seurat 会导致该测试失败，镜像需同时保留 pblat-cluster 1.1 辅助二进制。
<!-- /oe-app-note:auto -->
