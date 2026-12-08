<!-- oe-app-note:auto:3dd4dad/24.03-lts-sp4 -->
## 自动沉淀：3dd4dad / 24.03-lts-sp4

IRVSP 无 release tag，版本以 commit 短哈希 3dd4dad 锚定，v2 源码通过仓库内 src_irvsp_v2.tar.gz / src_trace_v2.tar.gz 快照固定。gfortran 适配需将 ifort、-fpp、-FR 替换为 -cpp/-ffree-form，并修正 STOP"、== .true.、IF(.not. IR) 等非标准写法——属编译器兼容而非 ARM 专属。注意同仓 2.0 tag 的 Dockerfile 仍走 raw/master 未按 commit 固定，可复现性弱于 3dd4dad。
<!-- /oe-app-note:auto -->
