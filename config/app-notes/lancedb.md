<!-- oe-app-note:auto:0.42.1/24.03-lts-sp4 -->
## 自动沉淀：0.42.1 / 24.03-lts-sp4

`tests/test.sh` 以 `: "${EXPECTED_VERSION:?...}"` 强制要求 EXPECTED_VERSION，手工用 `docker run` 运行测试时必须加 `-e EXPECTED_VERSION=<固定版本>`，否则脚本在测试前直接退出；该值需与 pip 安装的 lancedb 版本一致。
<!-- /oe-app-note:auto -->
