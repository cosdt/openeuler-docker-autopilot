<!-- oe-app-note:auto:1.36.1/24.03-lts-sp4 -->
## 自动沉淀：1.36.1 / 24.03-lts-sp4

BusyBox 官方在 busybox.net/downloads/ 提供同名 `.tar.bz2.sha256` 校验文件，可直接用 `echo '<hash>  <file>' | sha256sum -c -` 固定构建字节一致（1.36.1 的 sha256 为 b8cc24c9574d809e7279c3be349795c5d5ceb6fdf19ca709f80cde50e47de314）。源码编译类镜像应采用二次 FROM + COPY --from 剥离 gcc/make/wget 等构建依赖，与 image-info 的 `COPY --from` 用法暗示保持一致。
<!-- /oe-app-note:auto -->
