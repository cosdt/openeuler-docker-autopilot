<!-- oe-app-note:auto:6.0.1/24.03-lts-sp4 -->
## 自动沉淀：6.0.1 / 24.03-lts-sp4

- Seurat 6.0.1 可在 conda-forge 的 `r-seurat=5.5.1`（r45 build）依赖基础上源码安装；6.0.1 额外需要 `r-parallelly`、`r-rcppthread`、`r-uwot>=0.2.4`，这些依赖均有 linux-aarch64 或 noarch 构建。
- conda-forge 的 `r-pls` 没有 linux-aarch64 构建，但 `pls` 是纯 R 包，从 CRAN 源码安装即可同时满足双架构需求。
- conda-forge `r-base` 的 Makeconf 调用 `x86_64-conda-linux-gnu-cc` / `aarch64-conda-linux-gnu-cc`，需在环境内安装 `c-compiler`/`cxx-compiler`，否则 `R CMD INSTALL` 找不到编译器。
- 固定 `satijalab/seurat` v6.0.1 的 commit `540e547ad81282b12077fd512a31cac8e26d8da9`，clone 后校验 `git rev-parse HEAD`，可避免 tag 漂移。
- 只用 `TARGETARCH` 选择 micromamba 下载地址，两个架构都必须执行完整的 conda 安装与 Seurat 源码编译，不能用架构分支跳过构建。
<!-- /oe-app-note:auto -->
