<!-- oe-app-note:auto:26/24.03-lts-sp4 -->
## 自动沉淀：26 / 24.03-lts-sp4

本次修复发现的可复用信息：
- AmberTools26 源码包顶层目录为 `ambertools26_src`，`build/run_cmake` 默认 `CMAKE_INSTALL_PREFIX=$AMBER_BASE/ambertools26`（不是 `amber26`），所以 AMBERHOME 应为 `/opt/ambertools26`。
- 上游稳定版源码没有可直接 wget 的静态 URL（`/downloads/AmberTools26.tar.bz2` 返回 404），需向 `https://ambermd.org/cgi-bin/AmberTools26-get.pl` 以 `Name`/`Institution` 表单 POST 获取 tarball；GetAmber 页面给出 md5 `370620f5ddb646e552a182ce8625b78e`（约 597MB）。
- 仓库内置的 `cmake/UseMiniconda.cmake` 固定 Miniforge3 24.3.0-0，该版本自带 Python 3.10，故 PYTHONPATH 必须是 `lib/python3.10/site-packages`；Miniforge 从 24.5.0-0 起才切到 Python 3.12。
- openEuler 24.03-LTS-SP4 的 EPOL/main 仓库中没有 `rdkit`、`pdb2pqr` 等 Amber Python 依赖，dnf 的 python3 无法满足 Amber 的 Python 依赖，因此源码构建仍需 Miniforge/conda 提供这些包（已查 EPOL/main 包列表）。
- 仓库内仍无 `tests/test.sh`，无法据测试脚本对齐 usage；本次仅修正 usage 中的绝对路径并保留真实的 `tleap` 启动行为。
<!-- /oe-app-note:auto -->
