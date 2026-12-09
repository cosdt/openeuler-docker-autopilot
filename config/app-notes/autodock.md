<!-- oe-app-note:auto:1.2.7/24.03-lts-sp4 -->
## 自动沉淀：1.2.7 / 24.03-lts-sp4

- sp4 通过 `make C_PLATFORM=-pthread` 覆盖 `build/linux/release/Makefile` 的 `-static` 即可，无需 sed；工作树干净时 `git describe` 输出 `v1.2.7`，测试需同时兼容 `-mod`/`-dirty`。
- 上游 v1.2.7 的 `example/basic_docking/solution/1iep_receptor.box.txt` 就是包含 center/size 的合法 vina 配置文件，可直接作为 `--config` 功能测试输入。
<!-- /oe-app-note:auto -->
