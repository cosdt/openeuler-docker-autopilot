<!-- oe-app-note:auto:4.13.0/24.03-lts-sp4 -->
## 自动沉淀：4.13.0 / 24.03-lts-sp4

phono3py 4.13.0 is pure Python (setuptools + setuptools-scm) and pip install does NOT build the C extension; the C extension is an optional legacy backend built manually with CMake + nanobind<2.10. The default compute backend is the Rust `phonors` PyPI wheel (aarch64/x86_64 manylinux available), installed automatically. Keep phonopy pinned to the version range declared in pyproject.toml; installing unpinned `phonopy` risks pulling a newer 4.14 release that conflicts. The old `sed s/cmake.verbose/build.verbose/` is a harmless no-op on 4.13.0 (no such key in pyproject).
<!-- /oe-app-note:auto -->
