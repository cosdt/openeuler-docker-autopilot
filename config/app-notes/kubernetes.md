<!-- oe-app-note:auto:1.37.3/24.03-lts-sp4 -->
## 自动沉淀：1.37.3 / 24.03-lts-sp4

tests/test.sh 通过 find_bin 及通配路径 /usr/local/kubernetes-*/_output/bin/kubeadm 定位二进制，WORKDIR 必须严格等于 kubernetes-${VERSION}；kubelet 版本探测带 `|| true` 兜底，kubeadm 才是版本断言的硬依赖。构建用 `make -j$(nproc)` 即可双架构限并发、避免 OOM，同时产出 kubeadm/kubelet。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:1.37.4/24.03-lts-sp4 -->
## 自动沉淀：1.37.4 / 24.03-lts-sp4

### Go 工具链自动下载
- K8s 1.37.x 的 `go.mod` 声明 `go 1.26.0`，而 openEuler 24.03-sp4 的 dnf `golang` 为 1.24.2（偏旧）。无需改 Dockerfile：Go 默认 `GOTOOLCHAIN=auto` 会在 `make` 时自动从 `proxy.golang.org` 下载 `go1.26.11` 工具链。
- 前提是构建环境可访问 `proxy.golang.org`；若离线构建，需自行预置 go1.26+ 工具链或设 `GOTOOLCHAIN=local` 并升级 Go。
- `make -j$(nproc)` 约 3 分钟产出全部 cmd 二进制；tarball 约 42MB，tag 命名仍为 `v${VERSION}`，产物目录 `_output/bin` 结构未变。
<!-- /oe-app-note:auto -->
