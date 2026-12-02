<!-- oe-app-note:auto:0.42.1/24.03-lts-sp4 -->
## 自动沉淀：0.42.1 / 24.03-lts-sp4

- 0.42.1 在 PyPI 提供 manylinux_2_28 的 x86_64 与 aarch64 cp311-abi3 wheel，openEuler 24.03 自带 Python 3.11.6 可直接 pip 安装，无需源码编译。
- GitHub release 的 `lancedb-v*-aarch64-unknown-linux-gnu.tar.gz` 仅为 aarch64 制品且不是 Python 发行包，不能用于 x86_64/Python 功能测试，双架构应走 PyPI。
- 本 runner 访问 `https://pypi.tuna.tsinghua.edu.cn/simple` 返回 403，pip 安装会失败；改用默认官方 PyPI 索引可正常拉取。
- lancedb 0.42.1 依赖链较重（pyarrow、numpy、pydantic-core 等），安装约需 90MB+ 下载、10s 左右完成。
<!-- /oe-app-note:auto -->
