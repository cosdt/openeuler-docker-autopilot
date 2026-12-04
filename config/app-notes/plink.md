<!-- oe-app-note:auto:2.0.0/24.03-lts-sp4 -->
## 自动沉淀：2.0.0 / 24.03-lts-sp4

## plink 构建经验
- 上游 2.0.0-b.1.x 起 README 与官方 docker/Dockerfile 均使用 `2.0/build_dynamic`，不再推荐 `2.0/Makefile`；该路径默认 NO_AVX2/NO_SSE42/CPU_CHECK，双架构同源可用。
- `make -C 2.0/build_dynamic -j$(nproc) STATIC_ZSTD=` 使用系统 zstd；缺少 `STATIC_ZSTD=` 时会编译 bundled zstd。
- openEuler 24.03-SP4 包名：`zstd-devel`（不是 libzstd-devel）、`lapack-devel`（提供 lapacke.h 和 liblapacke.so，无 lapacke-devel）；cblas.h/lapacke.h 在 `/usr/include/openblas/`，构建前需 `ln -sf /usr/include/openblas/* /usr/include/`。
- 16 核 aarch64 全量编译约 4 分钟；GitHub release 只有 Linux x86/macOS 制品，无 Linux arm64 二进制，ARM 只能源码构建。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:2.2.0/24.03-lts-sp4 -->
## 自动沉淀：2.2.0 / 24.03-lts-sp4

PLINK 2.0 upstream has no 2.2.0 tag; v2.0.0-b.1.5 reports 'PLINK v2.0.0-b.1.5'. openEuler normalizes the 2.0.0 pre-release series to package version 2.2.0 (see Others/plink/meta.yml: 2.0.0-a.7.1 -> 2.2.0-a.7.1). Version-only tests must normalize 2.0.0* to 2.2.0* before comparing. Source build needs git gcc gcc-c++ make zlib-devel libzstd-devel openblas-devel lapack-devel plus the openblas include symlink; aarch64 build takes ~4-5 min.
<!-- /oe-app-note:auto -->
