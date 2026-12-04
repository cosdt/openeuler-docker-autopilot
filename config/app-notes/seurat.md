<!-- oe-app-note:auto:6.0.1/24.03-lts-sp4 -->
## 自动沉淀：6.0.1 / 24.03-lts-sp4

openEuler 24.03-LTS-SP4 的 dnf/EPOL 仅提供 R 4.0.5，而 Seurat 6.0.1 依赖 SeuratObject>=5.0.2（要求 R>=4.1），因此无法用 dnf 的 R 满足运行需求；conda-forge 的 r-seurat 只到 5.5.1，需先用其提供 5.5.1 依赖与 R 4.5.2，再从 GitHub tag v6.0.1 源码安装 Seurat。原 HPC/seurat 目录的 Dockerfile 实际构建的是 pblat-cluster 1.1，与目录名、meta.yml、image-info.yml 和上游 source_url 完全不符，审计需逐行核对构建源而非仅看元数据。
<!-- /oe-app-note:auto -->
