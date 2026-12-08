<!-- oe-app-note:auto:8.12.1/24.03-lts-sp4 -->
## 自动沉淀：8.12.1 / 24.03-lts-sp4

The runtime harness starts the image with its default ENTRYPOINT, so redis-server is already running as PID 1 (uid 909 via gosu) on tcp/6379 before test.sh is exec'd. Tests must probe PING first and reuse that server (and never SHUTDOWN it), resolving the pid via `pgrep -x redis-server`; otherwise a second server cannot bind, the expected pidfile is never written, and shutting down PID 1 kills the container (returncode 137). The legacy `start own server` path should remain as a fallback for entrypoint-overridden containers.
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:8.12.2/24.03-lts-sp4 -->
## 自动沉淀：8.12.2 / 24.03-lts-sp4

8.12.2 与 8.12.1 的构建相关差异仅为 src/version.h 及安全修复，Makefile、src/Makefile、deps/Makefile、src/config.c 均未变化，旧构建配方可直接沿用。GitHub release 源码包不含 modules/*/src，`make all` 会走 Redis-only 构建（不编译 vector-sets/search 等 bundle），如需 bundle 需另行拉取。md5 重链接步骤只处理与 redis-server 内容相同的普通文件，redis-cli/redis-benchmark 保持独立二进制。
<!-- /oe-app-note:auto -->
