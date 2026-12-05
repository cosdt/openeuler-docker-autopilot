<!-- oe-app-note:auto:0.52/24.03-lts-sp4 -->
## 自动沉淀：0.52 / 24.03-lts-sp4

## Circos 0.52 修复补充（多阶段与版本命令）
- `perl-GD` 2.78 的 RPM 已包含 `GD::Polyline`，运行时直接 `dnf install perl-GD` 即可，不要再 cpanm 编译 `GD`；无需单独安装 `GD::Polyline`。
- 剩余 `SVG`、`Math::Bezier`、`Math::Round`、`Math::VecStat`、`Set::IntSpan`、`Text::Format`、`Statistics::Basic`、`Statistics::Descriptive` 不在 openEuler 24.03 仓库，需在 builder 阶段用 `cpanm --local-lib=/opt/perl5` 安装后 `COPY` 到运行阶段。
- `circos -help` 经 `pod2usage()` 默认返回码为 2，不能用作默认 CMD 或冒烟测试；显示版本用 `perl -MCircos -e 'print $Circos::VERSION'`，并设置 `PERL5LIB=/opt/perl5/lib/perl5:/opt/circos/lib`。
- cpanminus 新 tag（如 1.9019、App-cpanminus-1.9018）根目录没有 `cpanm` 文件，raw 下载会 404；固定到 tag 1.9011 对应提交 `b37f6ebf8d84968b8bf2aaec3dbe08b88ef76c1f` 可稳定获取。
<!-- /oe-app-note:auto -->
