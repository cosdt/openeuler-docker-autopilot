<!-- oe-app-note:auto:4.5.3/24.03-lts-sp4 -->
## 自动沉淀：4.5.3 / 24.03-lts-sp4

Impala 4.5.3 的 `4.5.3` tag 当前指向 commit `fe42f7f4f2c6718e96554895130046ab11c20b20`，可用 `git clone --depth 1 --branch 4.5.3` 后 `git checkout <sha>` 固定来源。为匹配 package label 改写 `/etc/os-release` 时，务必用 `trap 'cp /tmp/os-release.orig /etc/os-release' EXIT`（或等价方式）保证 `buildall.sh` 失败时也恢复，避免镜像残留 centos/8 标识。
<!-- /oe-app-note:auto -->
