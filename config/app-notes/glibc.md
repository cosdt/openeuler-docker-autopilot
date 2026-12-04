<!-- oe-app-note:auto:2.42.9000/24.03-lts-sp4 -->
## 自动沉淀：2.42.9000 / 24.03-lts-sp4

glibc 开发快照版本（如 2.42.9000）仅存在于 git tag `glibc-2.42.9000`，GNU 发布镜像（ftp.gnu.org / tuna 镜像）不提供对应 release tarball，必须改用 `git clone --branch glibc-<VERSION>` 从 github.com/bminor/glibc 拉取，不能沿用 wget tarball 方式（否则 404）。该 git tag 已包含生成的 `configure`，签出后无需 autoconf 即可直接 configure。glibc 2.42+ 要求 GCC ≥12.1（openEuler 24.03 自带 12.3.1 满足），且 openEuler 24.03-lts-sp4 基础镜像已预置 python3 与 gawk，无需额外安装。
<!-- /oe-app-note:auto -->
