<!-- oe-app-note:auto:0.2.0/24.03-lts-sp4 -->
## 自动沉淀：0.2.0 / 24.03-lts-sp4

keybinder 0.2.0（GTK2）源码构建要点：configure.ac 默认启用 pygtk-2.0 绑定，openEuler 无该依赖，必须加 `--disable-python`；其 autogen.sh 末尾会自动执行 configure，需用 `NOCONFIGURE=1` 先生成构建系统再自行 configure。GTK2 版安装头文件到 /usr/local/include/keybinder.h、库 libkeybinder.so，且不生成 pkg-config 文件，不能照搬 3.0 的 `pkg-config keybinder-3.0` 断言。
<!-- /oe-app-note:auto -->
