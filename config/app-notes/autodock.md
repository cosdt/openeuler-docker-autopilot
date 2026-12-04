<!-- oe-app-note:auto:1.2.7/24.03-lts-sp4 -->
## 自动沉淀：1.2.7 / 24.03-lts-sp4

sp4 使用 `make C_PLATFORM=-pthread` 命令行覆盖替代 sp3 的 `sed -i 's/-static //g' Makefile`，因此 /autodock-vina 工作区保持干净，`vina --version` 实际输出 `AutoDock Vina v1.2.7`（无 `-mod`）；测试中的 `-mod/-dirty` 剥离只是防御逻辑，注释仍描述 sed 打补丁，属过时说明但不影响断言结果。上游 v1.2.7 release 同时提供 aarch64 预编译产物，可作为 ARM 支持佐证。
<!-- /oe-app-note:auto -->
