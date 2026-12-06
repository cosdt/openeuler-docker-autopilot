<!-- oe-app-note:auto:6.0.7.13/24.03-lts-sp4 -->
## 自动沉淀：6.0.7.13 / 24.03-lts-sp4

FSL 的 aarch64 conda 构建从 6.0.7.19 才开始；6.0.7.13~6.0.7.18 仅提供 linux-64/macos。升级前可先查 https://fsl.fmrib.ox.ac.uk/fsldownloads/fslconda/releases/manifest-<ver>.json 的 platform 列表确认目标架构是否存在。fslinstaller 安装后 /usr/local/fsl 约 9.7G，镜像 COPY 阶段需预留约 20G 以上磁盘；安装依赖仅需 findutils，运行阶段需 file。
<!-- /oe-app-note:auto -->
