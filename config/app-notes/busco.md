<!-- oe-app-note:auto:6.1.0/24.03-lts-sp4 -->
## 自动沉淀：6.1.0 / 24.03-lts-sp4

BUSCO 6.0 起源码直接 import matplotlib、numpy、requests（新增 --plot 与运行统计），仅装 pandas/bio 会导致 import busco 失败；openEuler 24.03-LTS-SP4 的 dnf 仓库提供 python3-numpy/python3-pandas/python3-requests/python3-matplotlib，但没有 biopython，需 pip 安装。源码 pip 安装会在 3.11 下正常生成 busco-6.1.0 wheel 并创建 /usr/local/bin/busco。
<!-- /oe-app-note:auto -->
