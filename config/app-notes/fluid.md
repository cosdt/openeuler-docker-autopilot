<!-- oe-app-note:auto:1.0.8/24.03-lts-sp4 -->
## 自动沉淀：1.0.8 / 24.03-lts-sp4

## 补充经验：1.0.8 版本自证与 usage

- 版本变量位于仓库根包 `github.com/fluid-cloudnative/fluid`（package fluid），ldflags 必须写 `-X github.com/fluid-cloudnative/fluid.version/gitCommit/gitTag/gitTreeState`；仅按上游 Makefile 注入而不设 gitTag 时，`version --short` 仍会输出 `v1.0.8+<sha>`，需同时设 gitTag=v1.0.8、gitTreeState=clean 才输出干净的 `v1.0.8`。
- fluid 各组件为 cobra 命令：`fluid-webhook`、`fluid-csi` 直接运行只打印帮助，必须带 `start` 子命令；`fluid-csi start` 还强制要求 `--nodeid` 与 `--endpoint`。四个二进制均支持 `version --short`。
<!-- /oe-app-note:auto -->
