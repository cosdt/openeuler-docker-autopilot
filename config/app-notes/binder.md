<!-- oe-app-note:auto:0.2.0/24.03-lts-sp4 -->
## 自动沉淀：0.2.0 / 24.03-lts-sp4

openEuler 的 `binder` 镜像实际是 keybinder。keybinder-3.0 系列只有 v0.3.0/v0.3.1/v0.3.2，不存在 keybinder-3.0-v0.2.0（归档 404）；真正的 0.2.0 是旧 GTK2 分支 tag `v0.2.0`（configure.ac: AC_INIT(keybinder, 0.2.0)，依赖 gtk+-2.0）。SP4 仓库仅提供 keybinder3-0.3.2，无 0.2.0 包，故 0.2.0 只能源码构建；构建需 gtk2-devel、libX11/Xext/Xrender-devel、autotools，并用 `--disable-python` 跳过过时的 pygtk/python2 绑定。0.2.0 目录下的 Fix-gtk-doc-build-failure.patch 仅适用于 3.0 系列的 gtk-doc 文档，不能套用到 v0.2.0。
<!-- /oe-app-note:auto -->
