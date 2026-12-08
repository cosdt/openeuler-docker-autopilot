<!-- oe-app-note:auto:4.2.0/24.03-lts-sp4 -->
## 自动沉淀：4.2.0 / 24.03-lts-sp4

## 4.2.0 repair notes (aarch64 FE readiness)
- StarRocks FE is architecture-independent: `StarRocks-4.2.0-ubuntu-{amd64,arm64}.tar.gz` ship byte-identical `fe/bin/*`, `fe/conf/fe.conf` and the same 576 `fe/lib` jars (including `librocksdbjni-linux-aarch64.so`). FE-only failures across arches are almost always timing/resource, not missing ARM artifacts.
- The harness (`native_validation._run_runtime_test`) starts the image with its real ENTRYPOINT (`start_fe.sh --daemon` + `tail -f /dev/null`), waits `wait_timeout` in mode `none`, then `docker exec`s `tests/test.sh`. The test must NOT blindly start a second FE: two JVMs race on `fe/meta` and port 8030.
- FE `/api/health` returns OK in ~35s under qemu aarch64 and ~4s on x86; `-Xmx8192m` starts even under a 2 GiB cgroup because max heap is not precommitted.
- `ps`/`getopt` are present after installing `util-linux`; a `/proc/*/cmdline` scan for `com.starrocks.StarRocksFE` is a dependency-free way to detect a running FE.
- The harness caps `test.sh` at 600s; keep the total FE wait below that.
<!-- /oe-app-note:auto -->
