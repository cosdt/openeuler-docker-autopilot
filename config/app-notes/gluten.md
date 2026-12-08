<!-- oe-app-note:auto:1.7.0/24.03-lts-sp4 -->
## 自动沉淀：1.7.0 / 24.03-lts-sp4

## Gluten 1.7.0 镜像构建补充

- 用 `./dev/builddeps-veloxbe.sh`（无参，内部完成 get_velox + setup 依赖 + Arrow/Velox/Gluten CPP）后再显式执行 `./build/mvn -Pbackends-velox -Pspark-3.5 -DskipTests clean install`；`buildbundle-veloxbe.sh` 的 maven 步骤同样是这两条 profile，漏掉 `-Pbackends-velox` 不会产出 Velox bundle。
- openEuler 24.03 基础镜像已内置 `EPOL` 与 `everything` 仓库，安装依赖时用 `--enablerepo=EPOL,everything` 即可（`libgsasl-devel` 只在 EPOL）。
- 动态链接构建时 `backends-velox` 会把 `cpp/build/releases` 下的 `.so` 资源打进 bundle JAR 的 `linux/<arch>/` 目录，但运行期仍需系统库以及 `/usr/local/lib{,64}` 里 glog/gflags 等共享库，多阶段 runtime 必须一并带上。
<!-- /oe-app-note:auto -->
