<!-- oe-app-note:auto:26.14.0/24.03-lts-sp4 -->
## 自动沉淀：26.14.0 / 24.03-lts-sp4

node 26.14.0 官方 release 同时提供 linux-x64 与 linux-arm64 tarball，SHASUMS256.txt 涵盖两者，`sha256sum --check --ignore-missing` 可校验下载的当前架构包；测试脚本建议补充 `node -e 'console.log(1+1)'` 功能断言，避免只做 `--version` 校验。
<!-- /oe-app-note:auto -->
