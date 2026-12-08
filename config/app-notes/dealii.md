<!-- oe-app-note:auto:9.8.0/24.03-lts-sp4 -->
## 自动沉淀：9.8.0 / 24.03-lts-sp4

- Full deal.II build (bundled boost/kokkos/taskflow/muparser/umfpack, external openmpi/openblas/lapack/zlib) took ~37 min with `make -j2` on a 16-core x86_64 host; `-j8` peaked ~16 GB RAM, so keep `-j2` on memory-constrained runners to avoid OOM.
- The build is self-contained: all other dependencies are bundled, so only `gcc/gcc-c++ openmpi-devel openblas-devel lapack-devel cmake git make zlib-devel` are required; runtime needs `openmpi openblas lapack zlib libgomp`.
- `include/deal.II/base/config.h` `DEAL_II_PACKAGE_VERSION` is a reliable exact-version assertion source (works across versions).
<!-- /oe-app-note:auto -->
