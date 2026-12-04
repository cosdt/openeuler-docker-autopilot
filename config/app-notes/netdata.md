<!-- oe-app-note:auto:2.13.0/24.03-lts-sp4 -->
## 自动沉淀：2.13.0 / 24.03-lts-sp4

- netdata 发布双架构静态自解压安装器 `netdata-{x86_64,aarch64}-v<ver>.gz.run`（约 314MB），无需源码编译，用 `yes | <run> -- --install-prefix=... --dont-start-it --dont-wait --non-interactive --no-updates --disable-telemetry` 安装即可。
- openEuler 24.03 基础镜像已含 shadow-utils/findutils 所需命令，`dnf install -y shadow-utils findutils` 可直接通过。
- v2.13.0 起 `netdata --help` 不再被识别（仅 `-h`），会打印用法但退出码为 1；若希望 CMD 冒烟测试返回 0 需改用 `-h`。
- 安装器体积大（~314MB），下载+安装约 60s。
<!-- /oe-app-note:auto -->
