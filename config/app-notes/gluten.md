<!-- oe-app-note:auto:1.7.0/24.03-lts-sp4 -->
## 自动沉淀：1.7.0 / 24.03-lts-sp4

## Gluten 1.7.0 repair 补充

- `ep/build-velox/src/get-velox.sh` 的 `apply_compilation_fixes` 在 Linux 上无条件执行 `sudo cp ... modify_arrow.patch`，`setup-openeuler24.sh` 的 Boost 安装也用 `${SUDO} ./b2`；openEuler 基础镜像默认没有 sudo，构建阶段必须显式 `dnf install sudo`（上游 `dev/docker/Dockerfile.centos8-dynamic-build` 也装了 sudo），否则 `builddeps-veloxbe.sh` 会在取 Velox 源码阶段直接失败。
- runtime 只复制 `dist` 时，功能测试不能再去源码树的 `gluten-core/target/generated-resources/` 读 build-info；构建期应把 `gluten-build-info.properties` 一并放进 `dist/`（或同时保留其源码路径），测试从 `dist/` 读取。
- `-Pbackends-velox` 才让 `backend_type=velox` 生效并产出非空的 `gluten-velox-bundle-*.jar`；只加 `-Pspark-3.5` 会得到字面量 `${backend_type}` 命名的空 bundle。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:1.8.0/24.03-lts-sp4 -->
## 自动沉淀：1.8.0 / 24.03-lts-sp4

## Gluten 1.8.0 构建经验

- 1.8.0 的 pom 默认 Spark 为 4.0.2，必须显式传 `-Pspark-3.5`（对应 Spark 3.5.5）才是现有镜像使用的 Spark 3.5 产物线；否则会按 Spark 4.0.2 构建。
- 仅用 `./build/mvn -Pspark-3.5 -DskipTests -T1C package` 在本环境 16 核约 4 分钟即可 BUILD SUCCESS（10 个 Maven 模块全过），无需 C++/Velox 工具链。
- 不要在该 Java-only 流程上加 `-Pbackends-velox`：gluten-arrow/backends-velox 能编过，但 `gluten-package` 的 shade 阶段会因多个模块的 `META-INF/LICENSE` 重复而失败（`duplicate entry: META-INF/LICENSE`）。如要真正产出 velox 原生 bundle，必须先跑 `dev/buildbundle-veloxbe.sh` 完成 C++ Velox 构建并处理该 shade 冲突。
- dist 复制步骤在 `dist` 已存在时会把已复制的 jar 再次匹配到（打印 `are the same file`），属预期噪音，命令末尾 `|| true` 已吞掉，不影响构建。
<!-- /oe-app-note:auto -->
