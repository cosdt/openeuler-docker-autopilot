<!-- oe-app-note:auto:8.12.1/24.03-lts-sp4 -->
## 自动沉淀：8.12.1 / 24.03-lts-sp4

The runtime harness starts the image with its default ENTRYPOINT, so redis-server is already running as PID 1 (uid 909 via gosu) on tcp/6379 before test.sh is exec'd. Tests must probe PING first and reuse that server (and never SHUTDOWN it), resolving the pid via `pgrep -x redis-server`; otherwise a second server cannot bind, the expected pidfile is never written, and shutting down PID 1 kills the container (returncode 137). The legacy `start own server` path should remain as a fallback for entrypoint-overridden containers.
<!-- /oe-app-note:auto -->
