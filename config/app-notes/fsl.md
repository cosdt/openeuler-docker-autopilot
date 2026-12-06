<!-- oe-app-note:auto:6.0.7.13/24.03-lts-sp4 -->
## 自动沉淀：6.0.7.13 / 24.03-lts-sp4

FSL 6.0.7.13 上游没有 linux-aarch64 构建：`releases/manifest.json` 与 `manifest-6.0.7.13.json` 的 platform 只有 `linux-64`、`macos-64`、`macos-M1`，`linux-aarch64` 从 6.0.7.19 才出现；`fsl-6.0.7.13_linux-aarch64.yml` 返回 404，`fsl-6.0.7.19_linux-aarch64.yml` 返回 200。aarch64 conda 频道也缺少 6.0.7.13 时代依赖的 `fsl-miscmaths 2203.2`、`fsl-avwutils 2209.2`、`fsl-fdt 2202.8`、`fsl-utils 2203.4`，旧环境无法重建。禁止伪造版本或把 6.0.7.19 装到 6.0.7.13 名下；只有 x86_64 需求时可保持 6.0.7.13，需要 aarch64 时必须选 ≥ 6.0.7.19。
<!-- /oe-app-note:auto -->
