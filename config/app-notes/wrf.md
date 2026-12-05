<!-- oe-app-note:auto:4.8.1/24.03-lts-sp4 -->
## 自动沉淀：4.8.1 / 24.03-lts-sp4

已核对 WPS v4.7.0 的 `arch/configure.defaults`，其 x86_64 gfortran -> x86_64 PGI 这一 hunk 上下文与 v4.6.0 完全一致，现有 `aarch64.patch` 可直接沿用，无需重新生成；WPS v4.7.0 仍未内置 aarch64 stanza，ARM 构建继续依赖该补丁。另：WRF 4.8.1 在 aarch64 上第 3 项为 gfortran dmpar、第 4 项为 dm+sm，若追求与 x86_64 第 34 项同构应选第 3 项。
<!-- /oe-app-note:auto -->
