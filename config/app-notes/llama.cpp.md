<!-- oe-app-note:auto:1.1.1/24.03-lts-sp4 -->
## 自动沉淀：1.1.1 / 24.03-lts-sp4

- llama.cpp 1.1.x 的 CMakeLists 即使从 release tag 构建也默认 `LLAMA_BUILD_IS_DEV=ON`，必须显式传 `-DLLAMA_BUILD_IS_DEV=OFF` 才会输出精确版本号（否则为 `1.1.1-dev`）。
- 该版本使用 GNUInstallDirs，在 openEuler 基础镜像下共享库安装到 `/usr/local/lib64` 而非 `/usr/local/lib`；运行时 `LD_LIBRARY_PATH` 必须包含 `/usr/local/lib64`，否则 `llama-cli` 报 `libllama-cli-impl.so: cannot open shared object file`。
- CANN 9.1.0 基础镜像的 ENV 已自带 `libascendcl` 等库路径，构建无需额外安装依赖；`openssl-devel` 缺失只会关闭 HTTPS 支持，不影响构建。
- 16 核 x86_64 上 CANN Release 构建约 142 秒。
<!-- /oe-app-note:auto -->
