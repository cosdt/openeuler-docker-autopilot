<!-- oe-app-note:auto:9f48f2c/24.03-lts-sp4 -->
## 自动沉淀：9f48f2c / 24.03-lts-sp4

- openEuler 24.03-LTS-SP4 的 python3 包不提供 `python` 命令/软链，测试脚本必须调用 `python3`。
- 9f48f2c 是「部分 Py2->Py3 迁移」快照：仅有 `pathfind.py`/`kobasinit.py` 两个任务脚本及模块 `config`/`dbutils`/`discover`/`exception` 可用；`annotkit.py`/`fastakit.py`/`blast2ko.py` 与模块 `fasta`/`annot`/`ktree`/`kpath` 仍是 Py2 或已移除的 Biopython API，不可在 Py3 下导入或运行，测试不得触碰。
- 该快照没有统一的 `kobas` CLI（那是 8c81da9 之后才有的），入口是 per-task 的 `.py` 脚本。
- `pathfind.py -h`/`kobasinit.py -h` 会打印 Usage 但返回非零（-h 不在 getopt 定义里），断言输出而非退出码。
<!-- /oe-app-note:auto -->
