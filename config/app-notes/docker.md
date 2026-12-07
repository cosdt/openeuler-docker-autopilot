<!-- oe-app-note:auto:29.10.1/24.03-lts-sp4 -->
## 自动沉淀：29.10.1 / 24.03-lts-sp4

moby 官方在 download.docker.com/linux/static/stable/{x86_64,aarch64} 同时发布对应版本的 docker-<ver>.tgz 静态包，升级可优先走 binary，无需从源码构建。基础镜像 openeuler/openeuler:24.03-lts-sp4 自带 curl 但没有 wget，沿用旧脚本用 wget 时需 dnf 安装。静态包解压布局为 docker/{docker,dockerd,containerd,ctr,runc,docker-proxy,docker-init,containerd-shim-runc-v2}。
<!-- /oe-app-note:auto -->
