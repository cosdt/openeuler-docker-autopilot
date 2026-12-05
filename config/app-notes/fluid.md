<!-- oe-app-note:auto:1.0.8/24.03-lts-sp4 -->
## 自动沉淀：1.0.8 / 24.03-lts-sp4

v1.0.8 根包 version.go 的 getVersion 仅在 gitCommit、gitTag 均非空且 gitTreeState=clean 时直接输出 gitTag，否则回落到 version+短 sha（缺 gitCommit 时为 +unknown）。上游 Makefile 只注入 version/buildDate/gitCommit/gitTreeState，未注入 gitTag，因此直接 make build 会得到 v1.0.8+<sha>；Dockerfile 需额外加 -X github.com/fluid-cloudnative/fluid.gitTag=v1.0.8 才能得到干净的 v1.0.8。
<!-- /oe-app-note:auto -->
