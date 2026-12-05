<!-- oe-app-note:auto:4.5.3/24.03-lts-sp4 -->
## 自动沉淀：4.5.3 / 24.03-lts-sp4

Impala 4.5.3 构建仅需系统 python 启动 bootstrap_virtualenv.py；openEuler 24.03 的 dnf python3（3.11.6）配合 /usr/bin/python 软链即可，无需 Miniconda3-latest。libffi 3.0.13 在 aarch64 默认安装到 /usr/local/lib，必须显式 --libdir=/usr/local/lib64，否则 /usr/lib64/libffi.so.6 软链悬空。
<!-- /oe-app-note:auto -->
