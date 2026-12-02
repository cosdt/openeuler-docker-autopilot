<!-- oe-app-note:auto:11.14.0/24.03-lts-sp4 -->
## 自动沉淀：11.14.0 / 24.03-lts-sp4

RocksDB 11.14.0 的上游仓库已重定向到 meta/rocksdb，tag 仍为 v11.14.0（commit 3f56cbf4）。该版本 release 没有任何二进制 assets，install_candidates 中的 build-linux-arm 并非真实发布产物，只能源码构建。上游根目录无 Dockerfile，构建由 CMake 驱动；11.13.2→11.14.0 的 CMakeLists 仅新增 live_tune、db_split_merge、io_prefetch_scheduler 等源码并移除 Solaris 支持，未新增必需依赖或配置项。x86_64 全量编译约 5 分钟；可用 `db_bench --benchmarks=fillseq,readseq --num=1000` 做快速功能自检。
<!-- /oe-app-note:auto -->
