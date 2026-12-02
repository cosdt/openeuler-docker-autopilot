<!-- oe-app-note:auto:0.52/24.03-lts-sp4 -->
## 自动沉淀：0.52 / 24.03-lts-sp4

## Circos 0.52 修复补充
- openEuler 24.03-LTS-SP4 everything 仓库（x86_64/aarch64）同时提供 `perl-GD` 2.78 与 `perl-ExtUtils-MakeMaker` 7.70，cpanm 只承担仓库没有的纯 Perl 模块。
- 用 `cpanm --local-lib=/opt/perl5` 安装 CPAN 模块，再通过多阶段 `COPY` 与 `PERL5LIB=/opt/perl5/lib/perl5` 暴露，可避免把编译工具链和系统 Perl 目录混入运行镜像。
<!-- /oe-app-note:auto -->
