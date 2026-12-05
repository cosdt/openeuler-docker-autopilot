<!-- oe-app-note:auto:26/24.03-lts-sp4 -->
## 自动沉淀：26 / 24.03-lts-sp4

## AmberTools 26 构建要点
- 官方源码包无法从 `https://ambermd.org/downloads/AmberTools26.tar.bz2` 直接获取（404）；需向 `https://ambermd.org/cgi-bin/AmberTools26-get.pl` 发送 multipart POST（Name/Institution 非空）下载，官方 md5 为 `370620f5ddb646e552a182ce8625b78e`。
- 26 源码包解压目录为 `ambertools26_src`（不是 `amber26_src`），`run_cmake` 默认安装前缀为 `$AMBER_PREFIX/ambertools26`（不是 `/opt/amber26`），AMBERHOME 应为 `/opt/ambertools26`。
- 26 自带的 `cmake/UseMiniconda.cmake` 会显式 conda 安装 `python=3.12` 及 numba/gemmi/biopython/rich/freesasa/scikit-learn/sympy/pydantic/tmtools 等 v26 专用依赖；不要用 24.8 的旧版覆盖，否则缺少这些依赖。
- `run_cmake` 通过 `$AMBER_PREFIX/ambertools26/amber.sh` 暴露环境，最终阶段需设置 `AMBERHOME`、`PATH`、`LD_LIBRARY_PATH`，PYTHONPATH 指向 `$AMBERHOME/miniconda/lib/python3.12/site-packages`。
<!-- /oe-app-note:auto -->
