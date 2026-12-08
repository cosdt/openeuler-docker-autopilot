---
app: binder
---
# binder（keybinder）升级注意点

`Others/binder` 目录与镜像名 `openeuler/binder` 对应的上游是
[kupferlauncher/keybinder](https://github.com/kupferlauncher/keybinder)，一个在
GTK/X11 下注册全局快捷键的 C 库，**不是** `jupyterhub/binderhub`。看板与 Issue
证据常把 `Binder` 解析到 binderhub，那份 `source_url` 与本目录无关；生成/修复时
以本目录 `doc/image-info.yml` 的 `upstream`（`kupferlauncher/keybinder`，
`version_prefix: keybinder-3.0-v`）和 keybinder 的实际 tag 为准，并把身份差异写进
`assumptions`。

## 构建方式

源码构建，上游 tag 分两条线：

- GTK3 线：`keybinder-3.0-v0.3.0` / `v0.3.1` / `v0.3.2`（现有 `0.3.x` 目录用的就是这条）；
- 旧 GTK2 线：裸 tag `vX.Y.Z`，到 `v0.3.1` 为止（`v0.2.0` 也在其中），configure.ac
  里是 `gtk_version="gtk+-2.0"`。

不存在 `keybinder-3.0-v0.2.0`，按 3.0 前缀拼 0.2.0 会 404。

### 3.0.x

```
dnf install -y wget gcc-c++ make gtk-doc gtk3-devel gnome-common patch
wget https://github.com/kupferlauncher/keybinder/archive/refs/tags/keybinder-3.0-v${VERSION}.tar.gz
./autogen.sh && ./configure --enable-gtk-doc && make -j$(nproc) && make install
```

安装到 `/usr/local` 后：头文件 `include/keybinder-3.0/keybinder.h`、库
`lib/libkeybinder-3.0.so`、pkg-config `lib/pkgconfig/keybinder-3.0.pc`。

### 0.2.0（GTK2）

依赖 `gtk2-devel`、`libX11-devel` / `libXext-devel` / `libXrender-devel`
（configure 用 `pkg-config --libs x11 xext xrender`）以及
`autoconf automake libtool pkgconf gnome-common`。openEuler 24.03 没有
Python 2 / pygtk-2.0，必须 `--disable-python`；`autogen.sh` 会通过
`gnome-autogen.sh` 自动调 configure，要自己传参数时用
`NOCONFIGURE=1 ./autogen.sh` 先生成构建系统再 configure。

安装结果是 `include/keybinder.h` 与 `lib/libkeybinder.so`，**没有** pkg-config
文件和 gtk-doc。

## 已知坑

- 目标仓 `0.2.0/24.03-lts-sp4/` 目前是 `0.3.2/24.03-lts-sp4/` 的逐字节拷贝
  （`ARG VERSION=0.3.2` 下载 `keybinder-3.0-v0.3.2`）；`meta.yml` 里
  `0.3.2-oe2403sp4` 重复出现两次、第二条指向 `0.2.0/.../Dockerfile`，README 与
  `doc/image-info.yml` 也有两行相同的 0.3.2 tag。修 0.2.0 必须同时改 Dockerfile、
  `meta.yml`、README、`doc/image-info.yml`，只改 Dockerfile 时 tag→Dockerfile
  映射仍然是错的。
- openEuler 24.03-LTS-SP4 的仓库只有 `keybinder3-0.3.2-11`（keybinder3 /
  keybinder3-devel / keybinder3-help，x86_64 与 aarch64 同一版本），没有 0.2.0
  的包，0.2.0 只能源码构建；也不要拿 keybinder3-0.3.2 的产物冒充 0.2.0。
- `Fix-gtk-doc-build-failure.patch` 来自 3.0 线（kupferlauncher/keybinder#16），
  只改 `docs/keybinder-docs.sgml`、去掉 `xml/tree_index.sgml` 的 include；v0.2.0
  没有 `docs/` 目录，patch 无法套用，0.2.0 也不要加 `--enable-gtk-doc`。
- 两个版本的公开 API 不同：v0.2.0 只有 `keybinder_init`、`keybinder_bind`、
  `keybinder_unbind`、`keybinder_get_current_event_time`；`keybinder_supported`、
  `keybinder_bind_full`、`keybinder_unbind_all`、
  `keybinder_set_use_cooked_accelerators` 是 3.0 才有的。`tests/test.sh` 的符号
  断言必须按实际构建的版本线写，不能两版共用。
- 直接 `wget` tag 归档没有校验和；动下载步骤时顺手固定 commit 或补 sha256。
  `make install` 装到 `/usr/local/lib` 后没有 `ldconfig`，运行期靠
  `ENV LD_LIBRARY_PATH=/usr/local/lib:$LD_LIBRARY_PATH`（后者可能未定义）。

## 验证

- 3.0.x：`pkg-config --exists keybinder-3.0`，`pkg-config --cflags --libs keybinder-3.0`
  应给出 `-I/usr/local/include/keybinder-3.0 -L/usr/local/lib -lkeybinder-3.0`；
  编译并运行一个 `#include <keybinder.h>` 的消费者程序验证头文件与库可用。
- 容器内没有 X11 display 时 `keybinder_supported()` 返回 FALSE，
  `keybinder_get_current_event_time()` 返回 `GDK_CURRENT_TIME`（0），可据此做运行期断言，
  不需要伪造版本输出。
- 0.2.0 没有 pkg-config，按 `-I/usr/local/include -L/usr/local/lib -lkeybinder` 编译。
- `tests/test.sh` 存在时以其为准。

<!-- oe-app-note:auto:0.2.0/24.03-lts-sp4 -->
## 自动沉淀：0.2.0 / 24.03-lts-sp4

本次确认 v0.2.0 为带注释 tag（tag 对象 7575f361ce10823303d441dc84f9a27fc2652f81）指向 commit 95a7f18821c68bf0c872ec6ee147e4b2b10f0e77；按 commit 归档解压目录是 `keybinder-<commit>`（按 tag v0.2.0 归档则是 `keybinder-0.2.0`，GitHub 会去掉前导 v），固定 commit+sha256 时注意目录名。openEuler 需装 `pkgconf-pkg-config`（仅 `pkgconf` 不一定提供 `/usr/bin/pkg-config`），configure 才能通过 AC_CHECK_PROG。`autogen.sh` 会经 gnome-autogen 自动执行 configure，必须 `NOCONFIGURE=1 ./autogen.sh` 后再手动 `./configure --disable-python`，否则默认启用 Python2/pygtk 绑定而失败。另：meta.yml 仍有重复的 `0.3.2-oe2403sp4` 键且缺 `0.2.0-oe2403sp4`，需按 0.2.0/24.03-lts-sp4/Dockerfile 登记。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:3.0/24.03-lts-sp4 -->
## 自动沉淀：3.0 / 24.03-lts-sp4

## binder（keybinder）

- 上游 keybinder 没有 `v3.0` / `keybinder-3.0-v3.0` tag；`keybinder-3.0` 是 GTK3 产品线，最新 release 为 `keybinder-3.0-v0.3.2`（commit `04ae06724d914c7d4fec6a2723edf9c6320ec502`，即 master HEAD），任何按 `keybinder-3.0-v3.0` 拼出的下载地址都会 404。
- openEuler 24.03-SP4 仓库已提供该 GTK3 线：`keybinder3` / `keybinder3-devel` / `keybinder3-help`（0.3.2-11.oe2403sp4，x86_64 与 aarch64 同版本）。按运行期依赖策略可直接 dnf 安装，头文件在 `/usr/include/keybinder-3.0/keybinder.h`、库在 `/usr/lib64/libkeybinder-3.0.so`，pkg-config 模块名 `keybinder-3.0`，无需源码编译，也不再需要 gtk-doc 及 `Fix-gtk-doc-build-failure.patch`。
- 如需保持镜像可直接编译示例，保留 `gcc-c++`、`make` 依赖，用户用 `pkg-config --cflags --libs keybinder-3.0` 即可编译 `#include <keybinder.h>` 的消费者程序。
<!-- /oe-app-note:auto -->
