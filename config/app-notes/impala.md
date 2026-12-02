<!-- oe-app-note:auto:4.5.3/24.03-lts-sp4 -->
## 自动沉淀：4.5.3 / 24.03-lts-sp4

Impala 4.5.3 的 `bin/impala-config.sh` 固定 `IMPALA_OPENLDAP_VERSION=2.4.47`，且 `patches/build_impala.patch` 会把 `/usr/local/openldap-2.4.47` 拷入 toolchain，因此必须源码构建该版本，openEuler dnf 的 openldap 2.6 无法替代；OpenSSL 同理需 1.1.1 ABI。系统 Python 只用于启动 `infra/python/bootstrap_virtualenv.py`，真正的构建/测试 venv 由 toolchain 自带 Python 2.7.16/3.8.18 创建，因此用 dnf python3（openEuler 24.03 为 3.11.6）并补一个 `python` 软链即可，无需 Miniconda。libffi 3.0.13 在 aarch64 默认装到 /usr/local/lib，必须显式 `--libdir=/usr/local/lib64` 才能让 /usr/lib64 的软链生效。`impalad --version` 由 gflags `SetVersionString` 支持，可在构建末尾做真实产物版本校验。
<!-- /oe-app-note:auto -->
