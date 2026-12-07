<!-- oe-app-note:auto:6.0.1/24.03-lts-sp4 -->
## 自动沉淀：6.0.1 / 24.03-lts-sp4

- pblat-cluster 1.1 的 aarch64 适配已抽取为同目录 aarch64.patch：`Makefile` 的 MACHTYPE=x86_64→aarch64，以及 `lib/htmshell.c` 删除 `args != NULL`（va_list 在 aarch64 为结构体）。`-fcommon` 属 GCC10+ 兼容保留内联；`htslib/Makefile` 的 x86_64 sed 在上游 1.1 无匹配，已移除。
- 该上游仓库仅有 tag 0.1/0.2/0.3/1.0/1.1，不能按镜像 6.0.1 直接 clone，需用独立 ARG 固定构建 tag 并将版本号用于镜像标签。
<!-- /oe-app-note:auto -->
