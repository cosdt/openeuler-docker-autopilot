<!-- oe-app-note:auto:2.6.0/24.03-lts-sp4 -->
## 自动沉淀：2.6.0 / 24.03-lts-sp4

curve 上游没有 v2.6.0 正式 tag，2.6.0 对应 v2.6.0-latest（0897e58）。mk-tar.sh 通过 `git status` 中的 `HEAD detached at <tag>` 解析版本，必须检出 tag 而不是裸 commit，否则会回落为 9.9.9+<commit>。v2.6.0 要求 bazel 4.2.2（openEuler 仓库仅有 5.3.0），且 thirdparties/etcdclient/Makefile 硬编码 go1.12.8.linux-amd64，跨架构构建时要替换为对应架构的 Go 包；tools-v2 还需要系统 Go、protoc 与 musl-gcc。
<!-- /oe-app-note:auto -->
