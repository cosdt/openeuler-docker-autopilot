<!-- oe-app-note:auto:3.6.0/24.03-lts-sp4 -->
## 自动沉淀：3.6.0 / 24.03-lts-sp4

- openEuler 24.03-LTS-SP4 的 dnf 在 amd64/aarch64 均提供 golang 1.24.2，可直接替代 Go 源码包下载，且满足 3.6.0 的 Go >=1.18 要求。
- Dockerfile 的 `COPY build/bin/* /usr/local/bin/` 会把 `build/bin/blobstore/` 内容平铺到 `/usr/local/bin/`，审计中“保留 blobstore 子目录”的判断与实际 Docker COPY 行为不符；无需额外移动文件。
- 运行镜像不需要 Go 工具链，仅复制 CubeFS 构建产物即可。
- 本仓 cubefs 目录没有 tests/test.sh，本次输出契约仅含 Dockerfile 与 image-info，未新增测试脚本。
<!-- /oe-app-note:auto -->
