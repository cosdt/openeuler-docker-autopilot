<!-- oe-app-note:auto:3.44.0/24.03-lts-sp4 -->
## 自动沉淀：3.44.0 / 24.03-lts-sp4

- Chroma 的语义版本 3.44.0 对应上游 git tag `chroma-3-44-0`；上游仓库没有官方 Dockerfile，需按 autoreconf + `configure --with-qdp` 源码构建，`-std=c++14` 必需。
- 构建链顺序必须是 QMP -> QDP++ -> Chroma；依赖版本沿用 qmp2-5-2、qdp1-46-0 可正常构建。x86_64 16 核下 QMP 约 5s、QDP++ 约 31s、Chroma 约 3.5-4min，整体镜像构建约 7.5min。
- QMP/QDP++/Chroma 均以静态库链接，最终二进制仅动态依赖 libxml2/z/lzma/libstdc++，而 openEuler 24.03-lts-sp4 运行时基础镜像已自带这些库，runtime 阶段无需额外 dnf 安装。
<!-- /oe-app-note:auto -->
