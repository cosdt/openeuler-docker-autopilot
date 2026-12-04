<!-- oe-app-note:auto:4.56/24.03-lts-sp2 -->
## 自动沉淀：4.56 / 24.03-lts-sp2

SeaweedFS 4.x 的 release 提供预编译静态二进制 `linux_amd64.tar.gz` / `linux_arm64.tar.gz`（内容均为单个 `weed` 可执行文件，Go 1.27.4、CGO 关闭），在 openEuler glibc 环境直接解压即可运行，无需 dnf 依赖。升级可优先走二进制安装、免去源码编译。若必须源码编译，注意该版本工具链已要求 Go 1.27.4（旧版 1.23.3 已不满足），上游官方 Dockerfile.go_build 采用 golang:1.27-alpine 交叉编译并 CGO_ENABLED=0 静态构建。
<!-- /oe-app-note:auto -->
