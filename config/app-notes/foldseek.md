<!-- oe-app-note:auto:10.941/24.03-lts-sp4 -->
## 自动沉淀：10.941 / 24.03-lts-sp4

foldseek 的 `foldseek version` / 帮助信息只打印 40 位 git commit hash（如 941cd33ff...），不打印语义版本号；上游 release tag 形如 `<release>-<短hash>`（10-941cd33），openEuler 镜像版本目录名可能被版本后端转成 `<release>.<hash 数字前缀>`（10.941）。因此测试需按「提交哈希前缀」匹配，而非等值比较版本号。
<!-- /oe-app-note:auto -->
