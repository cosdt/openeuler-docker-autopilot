<!-- oe-app-note:auto:1.7.0/24.03-lts-sp4 -->
## 自动沉淀：1.7.0 / 24.03-lts-sp4

## Gluten 1.7.0 审计修复补充

- v1.7.0 的 `ep/build-velox/src/get-velox.sh` 默认引用 `IBM/velox` 的 `gluten-1.7.0-dft`；该名称现在是 tag 而非分支，`git ls-remote <repo> <name>` 仍能命中 tag，clone/checkout 可继续工作，但需固定父仓 commit 避免漂移。
- openEuler 24.03-SP4 已提供 `cmake-3.31.12`，上游 setup 仍固定 `pip cmake==3.31.4`；两者可共存，`/usr/local/bin` 会优先使用 pip 版本。dnf 虚包映射：`curl-devel`→`libcurl-devel`、`libuuid-devel`→`util-linux-devel`、`libzstd-devel`→`zstd-devel`，`libgsasl-devel` 在 EPOL。
- 预装上述依赖后设置 `INSTALL_PREREQUISITES=N`，可跳过 setup 脚本内重复的 `dnf update`，但脚本仍会执行 `install_velox_deps` 安装 Velox 依赖。
- 显式从 `package/target` 与 `cpp/build/releases` 复制产物，可在原生构建被上游脚本吞掉失败状态时让镜像构建直接失败，避免产出无 bundle/原生库的残缺镜像。
<!-- /oe-app-note:auto -->
