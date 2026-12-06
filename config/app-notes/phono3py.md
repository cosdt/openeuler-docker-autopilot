<!-- oe-app-note:auto:4.13.0/24.03-lts-sp4 -->
## 自动沉淀：4.13.0 / 24.03-lts-sp4

phono3py 4.13.0 is pure Python (setuptools + setuptools-scm) and pip install does NOT build the C extension; the C extension is an optional legacy backend built manually with CMake + nanobind<2.10. The default compute backend is the Rust `phonors` PyPI wheel (aarch64/x86_64 manylinux available), installed automatically. Keep phonopy pinned to the version range declared in pyproject.toml; installing unpinned `phonopy` risks pulling a newer 4.14 release that conflicts. The old `sed s/cmake.verbose/build.verbose/` is a harmless no-op on 4.13.0 (no such key in pyproject).
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:4.14.0/24.03-lts-sp4 -->
## 自动沉淀：4.14.0 / 24.03-lts-sp4

phono3py 4.14.0 的 pyproject.toml 相对 4.13.0 仅改动 phonopy 依赖区间，phonors>=0.9.0、requires-python>=3.11、build-system 均未变；无上游官方 Dockerfile。openEuler 仓库的 setuptools 为 68.0.0 低于 pyproject 要求的 >=77，但 pip 使用 PEP 517 隔离构建会自动下载满足版本的 setuptools，无需额外安装。4.14.0 没有 --version CLI 参数，版本应通过 `python3 -c "import phono3py; print(phono3py.__version__)"` 获取。
<!-- /oe-app-note:auto -->
