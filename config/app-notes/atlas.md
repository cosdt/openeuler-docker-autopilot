<!-- oe-app-note:auto:2.5.0/24.03-lts-sp4 -->
## 自动沉淀：2.5.0 / 24.03-lts-sp4

- `git clone --depth 1 --branch release-2.5.0` 后用 `git rev-parse HEAD` 校验等于 `234608315f29b643c2dd7632cad0e8ef2a15c696`，可在不拉取完整历史的情况下固定构建源。
- usage 中的 REST 版本验证依赖镜像内 `curl`，应显式安装而不是依赖基础镜像隐式提供。
- atlas_config.patch 内硬编码的日志路径可在 patch 应用后用 `sed` 修正，无需改动 patch 文件本身。
<!-- /oe-app-note:auto -->
