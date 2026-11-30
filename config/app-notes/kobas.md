<!-- oe-app-note:auto:9f48f2c/24.03-lts-sp4 -->
## 自动沉淀：9f48f2c / 24.03-lts-sp4

- KOBAS 无 release tag，版本即 commit SHA；此次 9f48f2c 是 Py2→Py3 迁移中途的 WIP 快照，`pip install` 前必须做机械 2to3 修复：config.py 的 `ConfigParser→configparser`、`os.environ.has_key→in`、`print` 语句，以及 kobasinit.py 的 `raise IOError, X → raise IOError(X)`。
- 依赖顺序致命：必须先 `dnf install python3-numpy`(1.24.3) 再 `pip install biopython`，否则 pip 拉 numpy>=2，与 dnf 的 scipy/statsmodels(numpy1.x 编译)二进制不兼容(pandas 报 `_ARRAY_API not found`)。
- 该 commit 的 `blast2ko.py`(序列注释)不可用：依赖 `Bio.Blast.NCBIStandalone`(biopython>=1.80 已删除)；仅 `pathfind.py`(通路富集)与 `kobasinit.py`(初始化)可用。
- `pathfind.py -h` / `kobasinit.py -h` 把 -h 当错误、退出码为 1，验证需 grep 输出而非依赖退出码。
- pip 不会把 `data_files` 的 `/etc/kobasrc` 装到 /etc(落入 site-packages)，而 config.getrc() 在 import 时执行，需手动 cp；`setup.py scripts=glob('scripts/*')` 遇 `__pycache__` 报 `Is a directory`，安装前需清理。
<!-- /oe-app-note:auto -->
