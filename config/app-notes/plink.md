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

## plink 构建要点
- 当前上游（v2.0.0-b.1.5）已提供 `2.0/build_dynamic`，官方构建方式为 `make -C build_dynamic -j$(nproc) STATIC_ZSTD=`，链接 `-llapacke -llapack -lopenblas`；旧版对 `2.0/Makefile` 的 sed 和 `-lgmp` 已不再需要。
- openEuler 没有 `lapacke-devel` 包，`lapack-devel` 已包含 `/usr/include/lapacke/lapacke.h` 和 `liblapacke.so`，直接安装 `lapack-devel` 即可。
- `openblas-devel` 的头文件在 `/usr/include/openblas`，仍需 `ln -sf /usr/include/openblas/* /usr/include/`。
- 看板给的 version 可能没有对应上游 tag（本次看板为 `2.2.0`，上游最高 tag 为 `v2.0.0-b.1.5`）；应固定到最新真实 tag，并将镜像版本与上游 tag 分开成 `VERSION` / `TAG` 两个 ARG，构建产物实际版本以 `plink2 --version` 为准。
<!-- /oe-app-note:auto -->
