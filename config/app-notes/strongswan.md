<!-- oe-app-note:auto:6.2.0/24.03-lts-sp4 -->
## 自动沉淀：6.2.0 / 24.03-lts-sp4

- strongSwan 上游 tag 不带 `v` 前缀，直接使用 `https://github.com/strongswan/strongswan/archive/refs/tags/${VERSION}.tar.gz` 即可。
- `make install` 默认把 `swanctl` 装到 `/usr/local/sbin`（不是 `/usr/local/bin`），测试脚本的 find_bin 已覆盖该路径。
- 源码构建依赖：`autoconf automake libtool libtool-ltdl-devel m4 gettext gettext-devel gperf flex bison pkgconfig`，缺少其中任一都会导致 autogen/configure 失败。
- 6.2.0 新增的 compsigs/ML-DSA 是库内实现，用 openEuler 自带 gmp/openssl 即可编译通过，无需额外依赖；aarch64 也无需源码修改。
<!-- /oe-app-note:auto -->
