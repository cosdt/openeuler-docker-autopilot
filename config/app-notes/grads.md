<!-- oe-app-note:auto:2.2.3/24.03-lts-sp4 -->
## 自动沉淀：2.2.3 / 24.03-lts-sp4

GrADS 2.2.3 的 src/gasdf.c 无条件 include udunits2.h，因此即使关闭 netCDF 也必须提供 UDUNITS-2；openEuler 24.03 SP4 仓库没有 udunits2 包，需源码构建。上游 configure.ac 使用 UDUNITS_LIBS/UDUNITS_CFLAGS，但 m4/udunits.m4 只定义 UDUNITS2_*，所以必须显式传入 CPPFLAGS/LDFLAGS/LIBS（如 -ludunits2），否则 netCDF/HDF4 链接会缺符号。HDF4 在 openEuler 仅有静态库并依赖 libtirpc，链接时需补 -ltirpc。GRIB2 探测硬编码 libgrib2c 与 libpng15，而 openEuler 的 g2clib-devel 只提供 libg2c_v1.6.0.a、libpng 为 1.6，可用软链兼容（g2clib 本身即按 libpng16 编译）。
<!-- /oe-app-note:auto -->
