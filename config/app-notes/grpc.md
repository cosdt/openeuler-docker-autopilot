<!-- oe-app-note:auto:1.86.0/24.03-lts-sp4 -->
## 自动沉淀：1.86.0 / 24.03-lts-sp4

- gRPC 1.86.0 上游要求 CMake >= 3.22；openEuler 24.03-LTS-SP4 的 dnf cmake 3.31.12 已满足，无需额外源。
- 除 git/gcc/gcc-c++/make/cmake/perl 外无新增系统依赖；helloworld 示例会链接 absl::flags/log 等目标，均由 bundled install 提供。
- `--recurse-submodules` 会拉取 opentelemetry-cpp 的大量嵌套子模块，克隆较慢但完整；16 核下从零构建约 28 分钟。
- 运行期不应删除 /usr/local/bin 下的 bssl、protoc-*、protoc-gen-upb* 等（旧清理逻辑未覆盖，属既有行为且无害）；切勿删除 /usr/local/lib，示例为静态链接故可安全删除。
- 若 dnf 阶段出现 repo.openeuler.org HTTP/2 stream 错误，属已知环境抖动，dnf 会自动重试，不需要改仓库配置。
<!-- /oe-app-note:auto -->
