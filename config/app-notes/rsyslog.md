<!-- oe-app-note:auto:8.2612.0/24.03-lts-sp4 -->
## 自动沉淀：8.2612.0 / 24.03-lts-sp4

rsyslog 官方发布 tarball 自带预生成的 configure，直接 ./configure --enable-mysql && make 即可，无需 autoreconf 或 autogen；MySQL 支持仅依赖现有 mysql/mariadb-devel 与 libfastjson/libestr 等。上游新版可能新增可选 configure 开关（如 GSSAPI stream），对最小 --enable-mysql 构建无影响，不要盲目添加依赖。源码构建在 x86_64 与 aarch64 上路径一致、无需架构补丁。
<!-- /oe-app-note:auto -->
