<!-- oe-app-note:auto:1.2.7/24.03-lts-sp4 -->
## 自动沉淀：1.2.7 / 24.03-lts-sp4

AutoDock-Vina v1.2.7 构建时不要用 sed 修改 build/linux/release/Makefile：该文件被 git 跟踪，改动会让 git describe --dirty 生成 v1.2.7-mod 并编译进 vina。改用 `make -j $(nproc) C_PLATFORM=-pthread` 覆盖静态链接选项，既能动态链接 boost，又能让 `vina --version` 精确输出 `AutoDock Vina v1.2.7`。Python 3 绑定构建：`yum install -y swig python3 python3-devel python3-numpy python3-setuptools python3-wheel python3-packaging` 后，在 `/autodock-vina/build/python` 执行 `python3 setup.py build install`；openEuler 24.03-SP4 的 swig 位于默认启用的 everything 仓库。
<!-- /oe-app-note:auto -->
