<!-- oe-app-note:auto:3.15/24.03-lts-sp4 -->
## 自动沉淀：3.15 / 24.03-lts-sp4

oneDNN 3.15 官方没有 v3.15/v3.15.0 git tag（codeload 404），仅有 v3.15-pc 且其 PROJECT_VERSION 仍为 3.14.0；3.15 发布线是 rls-v3.15 分支，需固定其 commit SHA 构建。源码包自带 third_party（含 KleidiAI），aarch64 默认 ONEDNN_AARCH64_USE_KAI=ON，无需额外子模块拉取。3.15 仍支持 ONEDNN_BUILD_EXAMPLES/ONEDNN_BUILD_TESTS；ONEDNN_VERBOSE=1 输出 oneDNN v3.15.0。
<!-- /oe-app-note:auto -->
