<!-- oe-app-note:auto:1.7.0/24.03-lts-sp4 -->
## 自动沉淀：1.7.0 / 24.03-lts-sp4

## 1.7.0 原生构建补充

- `dev/buildbundle-veloxbe.sh` 默认 `SPARK_VERSION=ALL` 会依次编译 Spark 3.3/3.4/3.5/4.0/4.1 多条线；只交付 Spark 3.5 时显式传 `--spark_version=3.5`，可显著缩短构建时间。
- 以 `INSTALL_PREREQUISITES=N` 跳过脚本内的 `dnf update`/`pip cmake`，在 Dockerfile 预装仓库自带 cmake(3.31.x)、ninja-build、ccache、autoconf/automake/libtool、pkgconf 即可。
- 默认 `enable_vcpkg=OFF` 的动态链接产物除 libgluten.so/libvelox.so 外，运行时还需 /usr/local/lib、/usr/local/lib64 下的 boost/glog/gflags 等共享库；多阶段运行时若只复制 dist 会缺库。
- 构建期 `get-velox.sh` 与 `build-velox.sh` 内部会调用 `sudo cp` / `sudo cmake --install`，基础镜像必须安装 sudo。
- spark-3.5 线按上游文档使用 JDK 8 构建（java-1.8.0-openjdk-devel）；Gluten 无独立版本命令，测试应以 bundle jar、libgluten.so、libvelox.so 等产物存在性和 Spark 查询路径断言，版本由固定上游 tag 证据核对。
<!-- /oe-app-note:auto -->
