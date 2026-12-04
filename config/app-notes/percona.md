<!-- oe-app-note:auto:26.7.0/24.03-lts-sp4 -->
## 自动沉淀：26.7.0 / 24.03-lts-sp4

## Percona Server 升级构建要点

- 26.x 起 boost 1.87 / curl / icu / protobuf / abseil 已随源码树内置（extra/ 下），不再需要 `-DDOWNLOAD_BOOST=1 -DWITH_BOOST=...`，且 `-DFEATURE_SET` 选项已删除，cmake 会警告 "Manually-specified variables were not used: FEATURE_SET"。
- 新增 `extra/jwt-cpp` 子模块（Thalhammer/jwt-cpp），构建前必须与 coredumper/libkmip/rocksdb 一并解压到对应目录；其 commit 由 tag 的 gitlink 决定，需用 `git ls-tree <tag> extra/jwt-cpp` 核对而不能沿用旧版本号。
- coredumper / libkmip / rocksdb 子模块 commit 与 8.4.10-10 一致，未变化。
- `mysqld --version` 输出形如 `26.7.0-1`（含 Percona 补丁号），功能测试按 `-`/`/` 切分即可命中目录名 `26.7.0`。
- aarch64 上 16 核全量源码构建约 18 分钟、峰值内存 ~16GB；编译期出现 boost geometry `-Wmaybe-uninitialized` 告警属正常，非致命。
- 运行期仅需系统 libssl/libcrypto/libaio/libnuma/libstdc++/libncurses/libz，bundled icu/protobuf/abseil 通过 lib/private 的 RPATH 自包含。
<!-- /oe-app-note:auto -->
