<!-- oe-app-note:auto:2.2.3/24.03-lts-sp4 -->
## 自动沉淀：2.2.3 / 24.03-lts-sp4

openEuler 24.03-SP4 的 OS/everything/EPOL 实际没有 udunits2-devel（已核对 repo.openeuler.org 的 repodata），而 GrADS v2.2.3 的 netCDF/HDF4 检测以 udunits2 为前置条件，需源码构建 UDUNITS-2（本仓已有 udunits-2 镜像使用 v2.2.28 + expat-devel + flex/bison/texinfo）。另外 GrADS configure.ac 在系统库分支把 udunits 库变量误写成 UDUNITS_LIBS/UDUNITS_CFLAGS，需显式传入这两个环境变量，否则 netCDF/HDF4 虽启用但链接缺少 -ludunits2。openEuler 的 g2clib-devel 只提供 /usr/lib64/libg2c_v1.6.0.a 且系统为 libpng16，而 GrADS m4/grib2.m4 硬编码 -lgrib2c/-lpng15，GRIB2 仍会被 configure 关闭；不要用 libpng15 符号链接或改上游 m4 强行启用，避免 ABI/链接风险。
<!-- /oe-app-note:auto -->
