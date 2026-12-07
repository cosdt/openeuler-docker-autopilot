<!-- oe-app-note:auto:1.10.1/24.03-lts-sp4 -->
## 自动沉淀：1.10.1 / 24.03-lts-sp4

archive.apache.org 在提供 1.10.1 二进制包的同时提供 `.sha512` 校验文件，可用 `sha512sum -c` 校验包完整性；下载类镜像应在 Dockerfile 内显式安装 curl，并将下载与解压用 `&&` 串联以保证失败短路。
<!-- /oe-app-note:auto -->
