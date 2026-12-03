<!-- oe-app-note:auto:16.5.0/24.03-lts-sp4 -->
## 自动沉淀：16.5.0 / 24.03-lts-sp4

openeuler/npmjs 基础镜像自带 Node v20.18.2 / npm 10.8.2，满足 next 16.5.0 的 engines>=20.9.0；其 entrypoint 为 /entrypoint.sh 且会把参数当作 npm 包名安装后退出，容器内重放验证需用 --entrypoint 覆盖（不影响 Dockerfile 构建）。npm 全局安装 next@16.5.0 约 10-20s，安装后 `next --version` 输出 `Next.js v16.5.0`。
<!-- /oe-app-note:auto -->
