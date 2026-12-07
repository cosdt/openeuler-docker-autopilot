<!-- oe-app-note:auto:5.2.5/24.03-lts-sp4 -->
## 自动沉淀：5.2.5 / 24.03-lts-sp4

- CPS 的 `config.h` 内部还 `#include <conf.h>`，而 configure 会在构建目录同时生成 `config.h`、`conf.h`、`precision.h`；只安装 config.h/precision.h 仍会因缺 conf.h 编译失败，三者必须一起装到 `-I` 指向的 include 根目录。
- 上游为 out-of-tree 构建：configure 运行在独立 build 目录，生成的头文件在 build 目录而非源码 `include/`，安装头文件时需从 build 目录取。
<!-- /oe-app-note:auto -->
