<!-- oe-app-note:auto:1.7.0/24.03-lts-sp4 -->
## 自动沉淀：1.7.0 / 24.03-lts-sp4

## Gluten 1.7.0 原生构建补充

- `dev/buildbundle-veloxbe.sh` 会先 source `builddeps-veloxbe.sh`；`source` 不带参数会把调用者的位置参数继续传入，因此 `--spark_version=3.5` 能同时限制原生构建与 Maven 只打 Spark 3.5，避免默认 `SPARK_VERSION=ALL` 构建全部 Spark 版本。
- setup 把依赖装到 `/usr/local` 且运行期依赖大量 dnf 系统库，瘦身的多阶段 runtime 若只 `COPY /opt/gluten` 会缺 libvelox.so/libgluten.so 的共享依赖；本项目改用单阶段镜像保证双架构运行。
- `dev/build-thirdparty.sh` 按固定 soname 拷贝系统库，openEuler 小版本或库升级时可能失败；单阶段镜像已保留系统库，可将其作为 best-effort 而不阻断主产物。
- 当前仓库仍缺 tests/test.sh，image-info 的 usage 无法与测试脚本逐条对齐；后续应补原生库/bundle 的冒烟测试入口。
<!-- /oe-app-note:auto -->
