<!-- oe-app-note:auto:10.6.0/24.03-lts-sp4 -->
## 自动沉淀：10.6.0 / 24.03-lts-sp4

Apache Lucene 10.6.0 官方 tgz 的 SHA512 为 `caf097c45734ec1878ae1d51ef38a3269fde3e61aed0671fc924b2def685d50cfdc0224376b11db705a706392d0ef777a7f80cbba5c9bd231b3469ac9151abb0`，archive.apache.org 与 dlcdn 内容一致。发行包自带 `bin/luke.sh`、`bin/luke.cmd`，无需再 COPY。注意上游 luke.sh 仅在覆盖 `LAUNCH_CMD` 的集成测试模式下才套 `xvfb-run`，容器内无头启动需显式 `xvfb-run ./luke.sh`。仓库仍无 `Bigdata/lucene/tests/test.sh`，补充测试前 usage 不应新增未验证命令。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:10.6.1/24.03-lts-sp4 -->
## 自动沉淀：10.6.1 / 24.03-lts-sp4

## 10.6.1

- 官方二进制发行包 SHA512（archive.apache.org 与 dlcdn 一致）：`fa3c4e9ccd2e2547fe007a56a9ce266b77ca636c7308ed55e9db400c01e5cb717a7cbee134d39ef93d9d08585d2f97cf6ada18f75d87bb08dfd415c066134333`。升级时可直接取 `https://archive.apache.org/dist/lucene/java/<ver>/lucene-<ver>.tgz.sha512`（内容格式 `<hash> *lucene-<ver>.tgz`）填入 ARG，无需自行计算。
- `lucene-<ver>.tgz` 约 73MB，CI 下载耗时约 3.5 分钟；`yum install java-21-openjdk-devel util-linux xorg-x11-server-Xvfb` 与解包层可被 BuildKit 缓存复用。
- 10.6.1 发行包目录结构与 10.6.0 相同：`bin/luke.sh`、`bin/luke.cmd`、`modules/`、`modules-thirdparty/`，`modules/lucene-core-<ver>.jar` 可读出版本号；无需额外 COPY luke.sh。
- 本应用采用官方二进制 tgz，不做源码编译（install_mode=binary）。
<!-- /oe-app-note:auto -->
