<!-- oe-app-note:auto:1.2.7/24.03-lts-sp4 -->
## 自动沉淀：1.2.7 / 24.03-lts-sp4

审计确认上游 v1.2.7 的目录与测试输入均真实存在：build/linux/release/Makefile、build/python/setup.py、example/basic_docking/solution/1iep_{receptor,ligand}.pdbqt 与 1iep_receptor.box.txt。sp4 用 `make C_PLATFORM=-pthread` 覆盖默认 `-static -pthread`，未改动跟踪文件，`git describe --tags` 输出 v1.2.7，故 `vina --version` 首行为 `AutoDock Vina v1.2.7`（无 -mod）；test.sh 仍保留 sp3 sed 打补丁的过时注释，但版本断言与对接断言逻辑正确。
<!-- /oe-app-note:auto -->
