<!-- oe-app-note:auto:1.0.8/24.03-lts-sp4 -->
## 自动沉淀：1.0.8 / 24.03-lts-sp4

Fluid v1.0.8 tag 对应 commit de578cd23c56a83b527ac00586ab1659cf460f68：按 commit 下载的 GitHub archive 解压目录为 fluid-<完整sha>（而非 fluid-1.0.8）。若要 <binary> version --short 输出干净的 v1.0.8，需同时注入 gitCommit、gitTag、gitTreeState=clean，仅注入 version 会因 gitCommit 为空仍拼出 +unknown。确定性发现 test.missing 属测试脚本缺失，不在本次 Dockerfile/image-info 交付范围内。
<!-- /oe-app-note:auto -->
