<!-- oe-app-note:auto:1.7.0/24.03-lts-sp4 -->
## 自动沉淀：1.7.0 / 24.03-lts-sp4

## Gluten 1.7.0 openEuler 24.03 构建要点

- 上游 `dev/buildbundle-veloxbe.sh` 一键完成原生库（Arrow→Velox→Gluten CPP）与 Maven 打包；其 `setup_linux` 对 openEuler 24.03 会调用 `ep/build-velox/src/setup-openeuler24.sh`，需提前准备 `dnf-plugins-core` 之外的 `ninja-build/cmake/autoconf/automake/libtool/libxml2-devel/libgsasl-devel/libuuid-devel` 及 `pip cmake==3.31.4`，否则依赖安装中断。
- aarch64 必须导出 `CPU_TARGET=aarch64`，否则 CMake 按 x86 `avx` 生成 `-mavx*` 标志导致编译失败；x86_64 可留空由 `/proc/cpuinfo` 自动检测。
- 动态链接产物除 `cpp/build/releases/libgluten.so`/`libvelox.so` 外，还需 `dev/build-thirdparty.sh` 生成 `gluten-thirdparty-lib-*.jar`；该脚本已内置 openEuler 24.03 分支（boost 1.84/glog 0.6 等），但依赖 `JAVA_HOME` 指向 JDK 17。
- bundle jar 实际名称为 `gluten-velox-bundle-spark3.5_2.12-<os>-1.7.0.jar`，从 `package/target` 显式复制即可，避免用 `find -exec cp` 造成同名覆盖。
<!-- /oe-app-note:auto -->
