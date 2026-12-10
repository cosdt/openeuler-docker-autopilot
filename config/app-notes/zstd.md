<!-- oe-app-note:auto:1.6.0/24.03-lts-sp4 -->
## 自动沉淀：1.6.0 / 24.03-lts-sp4

- zstd 上游仓库已由 facebook/zstd 迁移至 meta/zstd，旧 `github.com/facebook/zstd/releases/download/...` 会 301 重定向到 meta/zstd，仍可用；如需固定可直接用 meta/zstd。
- 每个 release 附带 `zstd-<ver>.tar.gz.sha256`，可直接下载取得校验值，比手填 taрball 哈希可靠。
- openEuler 24.03-lts-sp4 基础镜像自带 curl/tar/sha256sum，仅需 `dnf install -y gcc make`；经典 make 构建目标（lib-release、zstd-release、lib/programs install）跨版本稳定，无需其他依赖或模型预热。
- install_candidates 里的 `zstd-v1.6.0-win-arm64.zip` 是 Windows ARM64 二进制，Linux 容器不可用，必须走源码构建。
- dnf 阶段常因 openEuler `update` 镜像慢而长时间无输出，重试命中缓存后可完成；CI 注入 skip_if_unavailable=True 即对应此环境问题。
<!-- /oe-app-note:auto -->
