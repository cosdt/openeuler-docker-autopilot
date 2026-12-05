<!-- oe-app-note:auto:2.61.0/24.03-lts-sp4 -->
## 自动沉淀：2.61.0 / 24.03-lts-sp4

Ray 2.61.0 默认启用 token 认证（2.59.0 没有）：镜像内以 ray 用户执行 `ray get-auth-token --generate` 生成 `~/.ray/auth_token`，否则 CMD 的 `ray start --head` 会直接 PANIC；同一镜像派生的多节点共用该 token，正好满足集群要求。构建镜像时清华 PyPI 镜像可能返回 403，使用官方 `https://pypi.org/simple` 可稳定获取 ray 2.61.0 的 manylinux2014 x86_64/aarch64 wheel，无需源码编译，也无需架构分支。
<!-- /oe-app-note:auto -->
