<!-- oe-app-note:auto:0.52/24.03-lts-sp4 -->
## 自动沉淀：0.52 / 24.03-lts-sp4

- `circos -help` 走 Pod::Usage，退出码 2 且不打印版本，不能用于版本断言；版本应从 `lib/Circos.pm` 的 `$VERSION` 读取。
- Circos 0.52 的 GitHub tag 源码包（`refs/tags/0.52.tar.gz`）sha256 为 `edc604b49409e00071bd37d89c2ed2d34bdf18e140d94609a9e62c123834c7de`，可用于构建校验。
- cpanm 可固定到提交 `99cef089c7fc3188a19822f594515dbd5295b855`（1.7049）；cpanm 在 configure/build/test 阶段会设置 `PERL_USE_UNSAFE_INC=1`，因此可去掉 `--notest`。
<!-- /oe-app-note:auto -->
