---
app: nemo
---
# nemo 升级注意点

## 构建方式
- 多阶段 meson/ninja：先编译安装 `cinnamon-desktop` 与 `xapp`，再编译 nemo 本体；
- 依赖大量 GTK3 / gobject-introspection / GNOME 系 -devel 包。

## 已知坑
- 版本号带 `-unstable` 后缀（如 `6.8.4-unstable`），GitHub tag 与目录名必须完全一致。
- 旧文件有 `dnf update -y`；生成时不要新增全量升级。
- `meson setup` 的选项（`-Ddeprecated_warnings=false -Dgtk_doc=false`）来自旧文件，
  新版本若移除某个选项会直接报错，以该 tag 的 meson_options.txt 为准。
- 运行阶段依赖 `/usr/local/lib64` 的 LD_LIBRARY_PATH。

## 验证
- `nemo --help`；tests/test.sh 存在时以其为准。

<!-- oe-app-note:auto:6.8.6/24.03-lts-sp4 -->
## 自动沉淀：6.8.6 / 24.03-lts-sp4

- `nemo` 只要求 `cinnamon-desktop >= 4.8.0`、`xapp >= 2.0.0`，6.8 系列的 `cinnamon-desktop 6.8.2` 与 `xapp 3.4.4` 均可直接满足；这两个依赖建议固定到发布 tag 而非 `master`，避免上游主分支变动导致 6.8.6 无法编译。
- 6.8.4/6.8.5/6.8.6 的 `meson_options.txt` 与依赖列表没有变化，`-Ddeprecated_warnings=false -Dgtk_doc=false -Dselinux=true -Dvideo_preview=false` 继续有效；升级时只需关注 `meson.build` 的 project version 与依赖 tag。
- 现有 `dnf install` 依赖集已足够在 openEuler 24.03 LTS-SP4 上完成 x86_64 构建，未缺失包。
- 运行时 `xvfb-run -a nemo --version` 输出 `nemo 6.8.6`，`--help` 含 `--version`/`--quit`，可作为升级验证。
<!-- /oe-app-note:auto -->
