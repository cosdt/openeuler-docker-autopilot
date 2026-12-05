<!-- oe-app-note:auto:2.3.01/24.03-lts-sp4 -->
## 自动沉淀：2.3.01 / 24.03-lts-sp4

- 上游 tag 2.3.01 的 `config/` 目录没有 `generic-gnu-relo_mpi`，必须由 Dockerfile 通过 `COPY` 注入；Makefile 用 `include config/$(ARCH)_$(TYPE)` 引用，故 `ARCH=generic-gnu-relo`、`TYPE=mpi` 必须与注入文件名严格一致。
- 该配置仅提供 mpif90/mpicc 通用编译标志及 gfortran 12 兼容的 `-fallow-argument-mismatch`，不是 ARM 专用修改，无需提取为 aarch64 patch。
<!-- /oe-app-note:auto -->
