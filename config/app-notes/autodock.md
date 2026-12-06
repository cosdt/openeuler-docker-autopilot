<!-- oe-app-note:auto:1.2.7/24.03-lts-sp4 -->
## 自动沉淀：1.2.7 / 24.03-lts-sp4

## 审计补充：1.2.7 / 24.03-lts-sp4

- 上游 `build/makefile_common` 用 `git describe --tags --dirty` 注入版本；`git clone -b v1.2.7` 得到干净 tag 工作区，`vina --version` 输出 `AutoDock Vina v1.2.7`（无 `-mod`）。测试中关于 `sed` 修改 Makefile 导致 `-mod` 的注释是 sp3 旧逻辑，对 sp4 已过时但不影响提取与断言（会剥离 `-mod/-dirty`）。
- sp4 用 `make C_PLATFORM=-pthread` 命令行覆盖上游 `build/linux/release/Makefile` 硬编码的 `C_PLATFORM=-static -pthread`，规避 openEuler 缺 Boost 静态库的链接失败，且不弄脏工作区（这是与 sp3 的 `sed -i 's/-static //g'` 的关键差异）。
- v1.2.7 release 官方同时发布 linux aarch64/x86_64 的 vina 与 vina_split 二进制，可作为 ARM 支持佐证；源码构建无架构分支即可双臂工作。
- 测试所用 `example/basic_docking/solution/{1iep_receptor.pdbqt,1iep_ligand.pdbqt,1iep_receptor.box.txt}` 均存在于 v1.2.7，镜像保留 `/autodock-vina` 源码树故可直接引用。
<!-- /oe-app-note:auto -->
