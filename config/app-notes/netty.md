<!-- oe-app-note:auto:4.2.22/24.03-lts-sp4 -->
## 自动沉淀：4.2.22 / 24.03-lts-sp4

## Netty echo test vs. image CMD port conflict

- The runtime container is launched with the image CMD (`java -cp target/netty-demo-1.0-SNAPSHOT.jar demo.NettyDemo`) as PID 1, so port 8080 is already bound before `tests/test.sh` is exec'd in.
- Any test that launches its own `demo.NettyDemo` will die with `java.net.BindException: Address already in use`, producing the misleading `echo server exited before becoming ready` message.
- Robust pattern: probe `127.0.0.1:8080` (`(exec 3<>/dev/tcp/127.0.0.1/8080)`), and if it is already listening, reuse that server for the echo round-trip; only start a background instance when the port is free. This works whether the harness runs the CMD or overrides the entrypoint.
- Maven build of netty-all 4.2.22.Final takes ~12-16s once deps are cached; the shaded jar is replaced in place at target/netty-demo-1.0-SNAPSHOT.jar (`Version.identify()` reports `4.2.22.Final`).
<!-- /oe-app-note:auto -->
