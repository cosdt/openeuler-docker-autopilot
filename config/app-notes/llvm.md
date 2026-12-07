<!-- oe-app-note:auto:23.1.6/24.03-lts-sp4 -->
## 自动沉淀：23.1.6 / 24.03-lts-sp4

llvmorg-23.1.6 为真实 release（2026-11-17），官方同时提供 LLVM-23.1.6-Linux-X64.tar.xz 与 LLVM-23.1.6-Linux-ARM64.tar.xz；触发 Issue 证据里的 aarch64-pc-windows-msvc 是 Windows MSVC 包，不可用于 Linux。`clang --version` 输出含独立 `23.1.6` token，可被精确版本断言匹配；openEuler 24.03 的 dnf 无该上游版本，使用上游预编译包符合 policy。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:23.1.7/24.03-lts-sp4 -->
## 自动沉淀：23.1.7 / 24.03-lts-sp4

23.1.7 的 Linux 发布制品仍为 LLVM-<ver>-Linux-<X64|ARM64>.tar.xz，X64 约 2.01GB、ARM64 约 1.83GB；下载+解压约 3 分钟。install_candidate 仍误给 `clang+llvm-<ver>-aarch64-pc-windows-msvc.tar.xz`（Windows MSVC，Linux 不可用），应改用同名 Linux-ARM64 资产。无需源码修改，aarch64_patch 保持 null。
<!-- /oe-app-note:auto -->
