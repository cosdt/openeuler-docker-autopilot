<!-- oe-app-note:auto:26.7.0/24.03-lts-sp4 -->
## 自动沉淀：26.7.0 / 24.03-lts-sp4

- 26.7.0-1 只有 GitHub git tag、没有 release 产物（release API 404），必须源码构建；源码压缩包顶层目录为 `percona-server-Percona-Server-<tag>/`，`--strip-components=1` 可直接用。
- 该版本 `WITH_UNIT_TESTS` 默认 ON，建议显式 `-DWITH_UNIT_TESTS=OFF -DBUILD_TESTING=OFF`，否则会额外编译测试套件。
- 旧依赖列表之外，构建阶段还需要 `pkg-config` 与 `perl`（另加 `autoconf automake libtool patch`），cmake 才能找到 curl/openssl 并生成解析器。
- 源码全量构建在 16 vCPU 上约 19 分钟；安装树 strip 前约 1.8G、strip 后约 1.2G，`lib/private` 的 RPATH 在整体复制到相同安装前缀后仍可正常加载 bundled icu/protobuf/abseil。
- `WITH_AUTH_OPENID_CONNECT` 默认 ON，因此 jwt-cpp 子模块必须在 cmake 前就位；否则 auth_openid_connect 插件缺头文件。
<!-- /oe-app-note:auto -->
