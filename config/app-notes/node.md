<!-- oe-app-note:auto:26.14.0/24.03-lts-sp4 -->
## 自动沉淀：26.14.0 / 24.03-lts-sp4

26.14.0 相比 26.13.1 新增了同版本 SHASUMS256.txt 校验（sha256sum --check --ignore-missing），提升下载完整性/可复现性；该应用按 TARGETARCH 映射 x64/arm64 下载官方 node-v<ver>-linux-<arch>.tar.gz，两架构构建路径一致，仅产物名不同。
<!-- /oe-app-note:auto -->
