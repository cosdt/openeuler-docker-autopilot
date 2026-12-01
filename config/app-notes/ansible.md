---
app: ansible
---
# ansible 升级注意点

## 构建方式
- 多阶段：builder 阶段从 python.org 下载 CPython 3.12 源码，校验 sha256 后
  `--enable-shared` 编译安装到 `/usr/local/python3.12`；
- `python3.12 -m pip install ansible-core==${VERSION}`，运行阶段只复制 Python 目录。

## 已知坑
- `Python-${PYTHON_VERSION}.tgz` 的 sha256 与 Python 版本绑定；只改 ansible 版本时
  不要动它，改 Python 版本时必须同步更新 sha256。
- 运行阶段要重新写 `/etc/ld.so.conf.d/python3.12.conf` 并 `ldconfig`，否则
  `libpython3.12.so` 找不到。
- `pip install` 必须显式用 `python3.12`，不要依赖 PATH 里的系统 python。

## 验证
- `ansible --version`；tests/test.sh 存在时以其为准。

<!-- oe-app-note:auto:2.22.1/24.03-lts-sp4 -->
## 自动沉淀：2.22.1 / 24.03-lts-sp4

ansible-core 2.22.x 的 PyPI 元数据要求 python>=3.13；openEuler 24.03-lts-sp4 的 dnf 仓库只有 python3 3.11.6（无 python3.12/3.13 包），因此必须保留源码编译 CPython 3.13.18 的方式，不能用 dnf 的 python3 替代。后续升级若 ansible-core 继续抬高 Python 下限，需同步评估更换/升级源码编译的 Python 版本及其 sha256。
<!-- /oe-app-note:auto -->
