<!-- oe-app-note:auto:23.1.6/24.03-lts-sp4 -->
## 自动沉淀：23.1.6 / 24.03-lts-sp4

LLVM 21.x/23.x 的 GitHub release 沿用 `LLVM-<ver>-Linux-<X64|ARM64>.tar.xz` 命名，压缩包内含同名顶层目录，需 `--strip-components=1` 解压。aarch64 的 install_candidate 常给 `clang+llvm-<ver>-aarch64-pc-windows-msvc.tar.xz`（Windows MSVC 产物，不可用于 Linux），实际应改用 `LLVM-<ver>-Linux-ARM64.tar.xz`。预编译二进制在 openEuler 24.03 上可直接运行（`clang --version` 正常）。注意：dnf 偶发 `/var/cache/dnf` 残留导致 `[Errno 2] No such file or directory`，先 `dnf clean all` 再重试即可；arm64 制品约 1.8GB，构建耗时约 8 分钟。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:23.1.7/24.03-lts-sp4 -->
## 自动沉淀：23.1.7 / 24.03-lts-sp4

23.1.7 的 Linux 发布制品仍为 LLVM-<ver>-Linux-<X64|ARM64>.tar.xz，X64 约 2.01GB、ARM64 约 1.83GB；下载+解压约 3 分钟。install_candidate 仍误给 `clang+llvm-<ver>-aarch64-pc-windows-msvc.tar.xz`（Windows MSVC，Linux 不可用），应改用同名 Linux-ARM64 资产。无需源码修改，aarch64_patch 保持 null。
<!-- /oe-app-note:auto -->
