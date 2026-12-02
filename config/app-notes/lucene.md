<!-- oe-app-note:auto:10.6.0/24.03-lts-sp4 -->
## 自动沉淀：10.6.0 / 24.03-lts-sp4

Apache Lucene 10.6.0 官方 tgz 的 SHA512 为 `caf097c45734ec1878ae1d51ef38a3269fde3e61aed0671fc924b2def685d50cfdc0224376b11db705a706392d0ef777a7f80cbba5c9bd231b3469ac9151abb0`，archive.apache.org 与 dlcdn 内容一致。发行包自带 `bin/luke.sh`、`bin/luke.cmd`，无需再 COPY。注意上游 luke.sh 仅在覆盖 `LAUNCH_CMD` 的集成测试模式下才套 `xvfb-run`，容器内无头启动需显式 `xvfb-run ./luke.sh`。仓库仍无 `Bigdata/lucene/tests/test.sh`，补充测试前 usage 不应新增未验证命令。
<!-- /oe-app-note:auto -->
