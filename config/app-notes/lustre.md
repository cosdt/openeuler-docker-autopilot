---
app: lustre
build_timeout_minutes: 240
---
# lustre 升级注意点

## 构建方式
- 从 `lustre/lustre-release` 的 `${VERSION}` tag 源码
  `./autogen.sh && ./configure && make && make install`；
- 会同时编译内核模块与用户态工具，依赖 `kernel-devel` / `kernel-headers` /
  `elfutils-libelf-devel`。内核模块编译较慢，单架构验证预算已提高到 240 分钟。

## 已知坑
- `make KCFLAGS="-Wno-error=unused-label"` 是旧文件为了绕过新内核告警的补丁；
  升级后若仍在新内核上编译，保留它。
- 版本号是 `2.17.61` 这类三段数字，tag 与版本号一致（无 `v` 前缀）。
- `make install` 后要 `ldconfig`，否则运行阶段找不到库。

## 验证
- `lfs --version`；tests/test.sh 存在时以其为准。

<!-- oe-app-note:auto:2.17.63/24.03-lts-sp4 -->
## 自动沉淀：2.17.63 / 24.03-lts-sp4

- 容器内 `uname -r` 是宿主机内核，可能与镜像内 `kernel-devel` 版本不一致；lustre `configure` 会自动定位 `/usr/src/kernels/<kernel-devel版本>` 而非 `uname -r`，因此内核模块可正常编译，无需 `--with-linux` 手工指定。
- 源码 tarball 的 `LUSTRE-VERSION-GEN` 内含固定 `DEFAULT_VERSION`，无 git 时仍报告精确版本，可直接用于 `tests/test.sh` 的逐字版本校验。
- x86_64 上完整 `autogen+configure+make+install` 约 5 分钟（317s 构建），临时编译目录 `rm -rf` 前已完成 `make install`。
<!-- /oe-app-note:auto -->
