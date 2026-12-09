<!-- oe-app-note:auto:2026.11.23.00/24.03-lts-sp4 -->
## 自动沉淀：2026.11.23.00 / 24.03-lts-sp4

folly 升级经验（新增）：

- **PACKAGE_VERSION 不从 git tag 派生**：folly `CMakeLists.txt` 硬编码默认 `0.58.0-dev`（`if (NOT DEFINED PACKAGE_VERSION)`），导致 `libfolly.pc` 的 `Version:` 与 tag 不符。构建时务必加 `-DPACKAGE_VERSION=${VERSION}`，否则版本校验失败。
- **pkg-config 静态链接缺库**：folly 生成的 `libfolly.pc` 的 `Libs.private` 只包含路径型依赖（ssl/event/z/...），其 CMake-target 依赖（fmt、glog、gflags、Threads）只进 cflags 不进 `-l`。静态链接必须手动补 `-lfmt -lglog -lgflags -lpthread`（与 README 的 `-lfolly -lglog -lgflags -lfmt -lpthread` 一致）。
- **2026.11.23.00 API 变更**：`folly::json::serialize(const dynamic&)` / `folly::json::parse()` 已移除，改为需传 `serialization_opts` 的两参版本；命名空间 `folly` 下新增便捷函数 `folly::toJson(const dynamic&)` 与 `folly::parseJson(StringPiece)`，探测程序应改用后者。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:2026.11.30.00/24.03-lts-sp4 -->
## 自动沉淀：2026.11.30.00 / 24.03-lts-sp4

- 2026.11.30.00 仅含测试/头文件整理（io/async/test -> io/async/testing）与 cmake/folly-deps.cmake 的 OpenSSL 下载和 libatomic 探测调整，不影响本 Dockerfile 的依赖与构建参数；整镜像源码构建约 2 分钟（x86_64）。
- 上游无官方 Dockerfile，官方仍是从源码构建；升级时核对 tag 是否存在即可（v2026.11.30.00 = 6f6e650cd29674661d8bad040e29b12fc6df6676）。
- 继续保持不安装 liburing-devel：SP4 的 liburing 2.4 不满足 folly 的 io_uring ZCRX API，folly 会自动将 io_uring 集成编译排除，构建可正常通过。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:2026.12.07.00/24.03-lts-sp4 -->
## 自动沉淀：2026.12.07.00 / 24.03-lts-sp4

2026.12.07.00 相对上一版无构建面变化：folly-deps.cmake 未改，CMakeLists 变更均为测试（io/async/test -> io/async/testing、新增 rseq/mallctl 测试，BUILD_TESTS=OFF 不影响），folly/memcpy.S 仅 x86 AVX2 调优（__AVX2__ 守卫）不影响 aarch64。升级时可先比对 folly-deps.cmake 与 CMakeLists 是否触及依赖。
<!-- /oe-app-note:auto -->
