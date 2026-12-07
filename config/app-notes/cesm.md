<!-- oe-app-note:auto:2.1.5/24.03-lts-sp4 -->
## 自动沉淀：2.1.5 / 24.03-lts-sp4

- openEuler 24.03-LTS-SP4 的 mpich 4.0.3 将 mpicc/mpif90/mpiexec 放在 `/usr/lib64/mpich/bin`、共享库放在 `/usr/lib64/mpich/lib`，源码构建 pnetcdf 与运行 CESM 前必须把两者加入 PATH/LD_LIBRARY_PATH，否则 configure 找不到 MPI 且运行期缺 libmpi.so.12。
- 同一仓库提供 hdf5 1.14.5 与 netcdf 4.8.1（包名 netcdf/netcdf-devel），但没有 netcdf-fortran 和 pnetcdf，故后者仍需源码编译。
<!-- /oe-app-note:auto -->
