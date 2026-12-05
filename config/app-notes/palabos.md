<!-- oe-app-note:auto:2.3.0/24.03-lts-sp4 -->
## 自动沉淀：2.3.0 / 24.03-lts-sp4

Palabos v2.3.0 的 tag 实际指向 commit bba6dc6464fa23cb2dd936b83232d5f6284774a6，可在 clone 后 checkout 固定构建。系统安装时需把 src 与 externalLibraries 的内容平铺到 /usr/local/include（源码以 <Eigen3/...>、<tinyxml/...> 和 palabos2D.h 引用），libpalabos.a 放 /usr/local/lib，cavity2d 放 /usr/local/bin。仓储当前无 tests/test.sh，usage 仍以 v2.3.0 上游 README 的 cavity2d 流程为依据。
<!-- /oe-app-note:auto -->
