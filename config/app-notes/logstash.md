<!-- oe-app-note:auto:9.6.0/24.03-lts-sp4 -->
## 自动沉淀：9.6.0 / 24.03-lts-sp4

- 官方 tarball 体积约 463MB，下载/解压占构建主要时间；两个架构产物名均为 logstash-<ver>-linux-<x86_64|aarch64>.tar.gz。
- openEuler 基础镜像不含 env2yaml，需从 elastic/logstash:<ver> 官方镜像阶段 COPY /usr/local/bin/env2yaml 与 /usr/share/logstash/env2yaml；该镜像必须有对应 tag 和双架构 manifest。
- openEuler 上 `glibc-langpack-en` 被解析为已安装的 glibc-common，不会生成 en_US.UTF-8 locale，运行时会打印 setlocale 警告，但 logstash 正常启动（旧版同样行为，无需处理）。
- 用经典 docker build 时自动平台 ARG（TARGETPLATFORM/TARGETARCH）为空，自检须用 buildx docker-container builder 并指定 --platform。
<!-- /oe-app-note:auto -->
