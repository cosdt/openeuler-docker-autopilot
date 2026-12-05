<!-- oe-app-note:auto:2.6.0/24.03-lts-sp4 -->
## 自动沉淀：2.6.0 / 24.03-lts-sp4

curve v2.6.0 实际对应 v2.6.0-latest（0897e58）。bazel 4.2.2 官方提供 linux-x86_64/linux-arm64 预编译包，可直接按 TARGETARCH 下载，无需再源码编译 bazel 0.17.2；因此旧的 grpc/client/unix patch 与 WORKSPACE.patch 全部失效。GCC 11+ 修复应改用 b71f944 提交里的 thirdparties/brpc/fix-gcc11.patch，且用 `git apply --include='thirdparties/brpc/*' --whitespace=nowarn` 导入；不能用 --whitespace=fix，否则会裁掉内嵌 patch 的尾随空格导致 corrupt patch。tools-v2 由 mk-tar.sh 经 make 构建，需要 dnf 安装 golang、protobuf-compiler、musl-gcc；etcdclient 需按架构把 go1.12.8.linux-amd64 换成 arm64。上游文档注明 v2.6.0-latest 的 master 源码不支持 aarch64，如需 ARM 产物还要补 brpc/braft arm64 patch 并去掉 copts.bzl 中的 -msse4.2。
<!-- /oe-app-note:auto -->
