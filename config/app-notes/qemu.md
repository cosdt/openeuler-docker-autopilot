<!-- oe-app-note:auto:11.1.4/24.03-lts-sp4 -->
## 自动沉淀：11.1.4 / 24.03-lts-sp4

- 当 `download.qemu.org` 尚无目标 tag 的 release 归档（仅 git tag 已创建）时，改用 `https://github.com/qemu/qemu/archive/refs/tags/v${VERSION}.tar.gz`（解压目录为 `qemu-${VERSION}`）。
- GitHub tag 归档不内置 QEMU 的 wrap-git 子项目，构建期必须安装 `git`，否则 `./configure` 在 `keycodemapdb` 处报 "Git program not found"；装 git 后 meson 会自动从 gitlab.com 拉取 keycodemapdb / berkeley-softfloat-3 / berkeley-testfloat-3。
- 默认 `./configure` 为全目标构建（34 linux-user + 30 softmmu，约 6451 个 ninja 目标），16 核下 `make -j`（经 Makefile 转成 ninja 的 nproc+2 并行度）约 4~5 分钟。
<!-- /oe-app-note:auto -->
