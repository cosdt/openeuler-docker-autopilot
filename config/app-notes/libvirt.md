<!-- oe-app-note:auto:12.10.0/24.03-lts-sp4 -->
## 自动沉淀：12.10.0 / 24.03-lts-sp4

- 上游 v12.9.0 -> v12.10.0 的 `meson.build` 仅版本号变化，`meson_options.txt` 完全一致，无需新增/调整构建依赖。
- 使用 `download.libvirt.org/libvirt-${VERSION}.tar.xz` 源码包即可，源码编译后 `libvirtd` 安装到 `/usr/local/sbin`（`.pc`/库在 `/usr/local/lib64`）。
- 纯 C 工程，aarch64 原生 meson/ninja 构建即可，无需源码补丁或架构守卫。
- 旧依赖清单（含 systemd/libnl3/libcap-ng/librados/librbd/libiscsi 等）对 12.10.0 仍充分，容器内与 `docker build` 均一次通过。
<!-- /oe-app-note:auto -->
