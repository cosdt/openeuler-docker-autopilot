<!-- oe-app-note:auto:3.5.0/24.03-lts-sp4 -->
## 自动沉淀：3.5.0 / 24.03-lts-sp4

- openEuler 24.03-lts-sp4 的 openssl-devel 为 3.5.6（>=3.5.2），`USE_QUIC_OPENSSL_COMPAT=1` 仍可编译但上游会提示该兼容层已非必需，保留仅为最小差异且无副作用。
- 源码构建固定使用 `TARGET=linux-glibc`，aarch64 与 x86_64 同源，无需源码补丁；`USE_LUA=1 USE_PCRE2=1 USE_QUIC=1` 所需 lua-devel/pcre2-devel/systemd-devel 在 openEuler 仓库均可直接安装。
<!-- /oe-app-note:auto -->
