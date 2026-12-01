<!-- oe-app-note:auto:26.09/24.03-lts-sp4 -->
## 自动沉淀：26.09 / 24.03-lts-sp4

SPDK v26.09 上游已修复 26.01 的 pip-tools 兼容性问题：scripts/pkgdep/helpers.sh 的 pkgdep_setup_python_venv 现在显式执行 `python -m pip install -U "pip<26" setuptools wheel pip-tools ...`，把 venv 内 pip 固定到 <26，规避 pip>=26 移除 PackageFinder.allow_all_prereleases 引发的冲突，因此 26.09 无需再沿用 26.01 的 `sed -i 's/--upgrade-deps //' scripts/pkgdep/rhel.sh`（该字符串在 26.09 已不存在，直接 sed 反而无效）。venv 路径 `/var/spdk/dependencies/pip` 即 PIP_VIRTDIR 默认值，构建前加入 PATH 的写法正确。版本校验可用根目录 VERSION 文件（内容 `26.09.0`），`cut -d. -f1,2 VERSION` 得到 `26.09`。CONFIG_UNIT_TESTS=y 为默认值，`./configure && make` 默认会构建单元测试二进制，故 `CMD ["./test/unit/unittest.sh"]` 可直接运行。
<!-- /oe-app-note:auto -->
