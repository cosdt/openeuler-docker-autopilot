<!-- oe-app-note:auto:8.12.1/24.03-lts-sp4 -->
## 自动沉淀：8.12.1 / 24.03-lts-sp4

Redis 8.x 上游 tarball 不含 Dockerfile，`make all` 会委托 scripts/build.sh；补丁级升级先 diff src/version.h、src/config.c、deps/Makefile 确认构建流程未变。构建需保留 g++ 与 openssl-devel（jemalloc/TLS），完整编译约数分钟。
<!-- /oe-app-note:auto -->
