<!-- oe-app-note:auto:1.30.0/24.03-lts-sp4 -->
## 自动沉淀：1.30.0 / 24.03-lts-sp4

batchelor 版本跟随 Bioconductor 发布线：1.30.0 对应 Bioc 3.24 / R 4.6。openEuler 24.03-LTS-SP4 的 dnf 仓库 R 仅 4.0.5，无法满足 Bioc 3.24 的 R>=4.6 要求，因此必须沿用 Miniforge/conda-forge 的 r-base=4.6.2 + compilers 源码编译路线。安装 beachmat/BiocNeighbors/scuttle/batchelor 会编译 C++（conda gcc 15.3.0），需保留 make/gcc/gfortran 与 zlib/openssl/libcurl-devel；fastMNN 功能测试在 1.30.0 上仍通过（normalizeCounts 弃用告警可忽略）。
<!-- /oe-app-note:auto -->
