---
app: fbthrift
---
# fbthrift 升级注意点

## 构建方式
- 从 `facebook/fbthrift` 的固定 tag 源码 CMake 构建，依赖 folly/wangle 等
  Facebook C++ 组件；编译时间长，首次构建通常要几十分钟。

## 已知坑
- 版本号是日期格式（`2026.11.16.00`），tag 与版本号完全一致，不要补 `v` 前缀。
- 上游子模块/依赖版本跟随 tag 变化；克隆时要拿到该 tag 对应的 submodule 版本，
  不要复用旧版本的依赖提交。
- 编译内存占用高，`make -j` 并行度不宜盲目拉满。

## 验证
- 构建产物（thrift1 / libthrift）存在；tests/test.sh 存在时以其为准。

<!-- oe-app-note:auto:2026.12.07.00/24.03-lts-sp4 -->
## 自动沉淀：2026.12.07.00 / 24.03-lts-sp4

- v2026.11.30.00 -> v2026.12.07.00 之间 `tool/fbcode_builder/getdeps/{getdeps_platform,fetcher}.py` 及 `manifests/{libaio,fbthrift}` 完全一致，已有 openEuler 适配补丁可直接复用，升级通常只需改 `VERSION`。
- getdeps 会按新 tag 自动更新 fizz/mvfst/wangle 等依赖的 commit（本次为 fizz dfe9c81、mvfst c79104c、wangle f970b05），无需手工改 Dockerfile 依赖。
- 完整构建在本环境约 20 分钟（依赖 boost 1.83 编译占大头），构建成功后 `thrift1` 与 `libthrift*.a` 均在 `/usr/local/fbthrift` 下。
<!-- /oe-app-note:auto -->
