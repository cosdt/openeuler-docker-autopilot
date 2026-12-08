<!-- oe-app-note:auto:1.7.0/24.03-lts-sp4 -->
## 自动沉淀：1.7.0 / 24.03-lts-sp4

## Gluten 1.7.0 repair 补充

- `ep/build-velox/src/get-velox.sh` 的 `apply_compilation_fixes` 在 Linux 上无条件执行 `sudo cp ... modify_arrow.patch`，`setup-openeuler24.sh` 的 Boost 安装也用 `${SUDO} ./b2`；openEuler 基础镜像默认没有 sudo，构建阶段必须显式 `dnf install sudo`（上游 `dev/docker/Dockerfile.centos8-dynamic-build` 也装了 sudo），否则 `builddeps-veloxbe.sh` 会在取 Velox 源码阶段直接失败。
- runtime 只复制 `dist` 时，功能测试不能再去源码树的 `gluten-core/target/generated-resources/` 读 build-info；构建期应把 `gluten-build-info.properties` 一并放进 `dist/`（或同时保留其源码路径），测试从 `dist/` 读取。
- `-Pbackends-velox` 才让 `backend_type=velox` 生效并产出非空的 `gluten-velox-bundle-*.jar`；只加 `-Pspark-3.5` 会得到字面量 `${backend_type}` 命名的空 bundle。
<!-- /oe-app-note:auto -->
