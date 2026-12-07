<!-- oe-app-note:auto:2.2.3/24.03-lts-sp4 -->
## 自动沉淀：2.2.3 / 24.03-lts-sp4

- GrADS v2.2.3 的 GitHub tag 是 annotated tag，`git ls-remote` 中的 `5212846b...` 是 tag 对象，peeled commit 为 `067f2e83...`；固定构建源时应校验 peeled commit。
- GrADS 没有 `--version` 参数，版本核对可用 `grads -help`，输出 `Command line options for GrADS version 2.2.3:`。
- `openeuler/openeuler` 基础镜像的默认 CMD 是 `bash`，所以 `docker run -it image` 不会进入 GrADS，交互示例必须显式带 `grads`。
- udpt 登记的是插件绝对路径，`make install` 后应确认 `libgxdCairo.so`、`libgxpCairo.so`、`libgxdX11.so`、`libgxdummy.so`、`libgxpGD.so` 均已生成；显式 `--libdir=/usr/local/lib` 可避免 lib64 路径漂移。
<!-- /oe-app-note:auto -->
