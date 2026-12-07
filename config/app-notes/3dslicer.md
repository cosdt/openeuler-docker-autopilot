<!-- oe-app-note:auto:5.12.4/24.03-lts-sp4 -->
## 自动沉淀：5.12.4 / 24.03-lts-sp4

Slicer 的 `--version` 输出格式为 `Slicer <version>`（不是单独版本号），测试断言需匹配该前缀；该分支在 Python/GUI 初始化前 quickExit，因此在无显示环境中加 `QT_QPA_PLATFORM=offscreen` 即可返回。
<!-- /oe-app-note:auto -->
