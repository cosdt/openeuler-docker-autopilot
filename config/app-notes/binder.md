<!-- oe-app-note:auto:0.2.0/24.03-lts-sp4 -->
## 自动沉淀：0.2.0 / 24.03-lts-sp4

## keybinder / binder 版本与软件身份
- 目标仓 `Others/binder` 实际构建的是 keybinder（kupferlauncher/keybinder），而触发 Issue 的 `source_url` 指向 jupyterhub/binderhub 0.2.0，两者不是同一软件；修复以目标仓实际软件与固定上游 tag 为准，不能据此改成 BinderHub。
- keybinder 3.0 系列（tag 前缀 `keybinder-3.0-v`）只有 0.3.0/0.3.1/0.3.2，没有 0.2.0；0.2.0 属于旧 GTK2 系列（tag 为 `v0.2.0`，2010 年）。构建 0.2.0 必须使用 GTK2 源码，只改 ARG 会下载 404。
- keybinder v0.2.0 构建依赖：gtk2-devel、libX11/libXext/libXrender-devel、autoconf、automake、libtool、pkgconf、gnome-common（everything 仓库，用 `--enablerepo=EPOL,everything`）。openEuler 24.03 无 Python2/pygtk2，需 `./configure --disable-python`。
- v0.2.0 无 gtk-doc 与 .pc 文件，安装的是 /usr/local/include/keybinder.h 与 /usr/local/lib/libkeybinder.so；现有 `Fix-gtk-doc-build-failure.patch` 仅适用于 3.0 系列，0.2.0 不应用。
<!-- /oe-app-note:auto -->
