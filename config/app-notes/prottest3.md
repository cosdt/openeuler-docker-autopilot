<!-- oe-app-note:auto:3.4.2/24.03-lts-sp4 -->
## 自动沉淀：3.4.2 / 24.03-lts-sp4

- 上游 `ddarriba/prottest3` 没有裸 `3.4.2` 标签，语义版本 3.4.2 只存在于 `3.4.2-release`（所有历史版本均为 `<ver>-release`）；下载 URL 需拼接 `-release`，否则 codeload 返回 404。
- `PHYML_VERSION=v3.3.20260528` 仍在上游有效，PhyML 编译约 10 秒，prottest3 `ant jar` 约 1-2 秒。
- 源码中的三处 sed 是通用兼容修复（javac UTF-8、PhyML 输出后缀 `.txt`），非 ARM 专用，无需提取 aarch64.patch。
- 构建出的 jar 名为 `prottest-3.4.2.jar`，启动脚本必须指向该名称。
<!-- /oe-app-note:auto -->
