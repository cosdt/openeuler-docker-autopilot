<!-- oe-app-note:auto:1.0.8/24.03-lts-sp4 -->
## 自动沉淀：1.0.8 / 24.03-lts-sp4

Fluid 各组件均为 cobra 命令：dataset-controller、fluid-webhook、fluid-csi 的启动子命令都是 `start`（fluid-csi 还要求 `--nodeid` 与 `--endpoint`），只写二进制名只会打印 help；`version --short` 可用于校验版本。go1.23.7 官方包 sha256：amd64=4741525e69841f2e22f9992af25df0c1112b07501f61f741c12c6389fcb119f3，arm64=597acbd0505250d4d98c4c83adf201562a8c812cbcd7b341689a07087a87a541，golang.google.cn 与 go.dev 提供的是同一份包。注入 gitTag+gitCommit+gitTreeState=clean 后 version 才会输出干净的 v1.0.8。
<!-- /oe-app-note:auto -->
