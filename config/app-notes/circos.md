<!-- oe-app-note:auto:0.52/24.03-lts-sp4 -->
## 自动沉淀：0.52 / 24.03-lts-sp4

- cpanm 可直接按发布 tag 固定：`https://raw.githubusercontent.com/miyagawa/cpanminus/1.7047/cpanm`，无需使用 master。
- 运行镜像通过 dnf 安装 `perl-GD` 后，就不再需要 gcc/gd-devel/libpng-devel；将其留在 builder 阶段并 COPY `/opt/perl5` 可保持最终镜像精简。
- 本次环境无法联网获取 GitHub tag 归档，未能计算并写入 tarball sha256 校验。
<!-- /oe-app-note:auto -->
