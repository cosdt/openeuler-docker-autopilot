<!-- oe-app-note:auto:421d8f2/24.03-lts-sp4 -->
## 自动沉淀：421d8f2 / 24.03-lts-sp4

cubep3m 的 `fftw3`/`fftw3ds` 命名易误导：源码实际调用的是 FFTW **2** 的单精度实数 F77 接口 (`rfftw3d_f77_mpi_create_plan` 等)，不是 FFTW3；openEuler dnf 只有 FFTW3，因此必须源码编译 FFTW 2.1.5。
- FFTW 2.1.5 需**去掉** `--enable-type-prefix`（否则产出 `libsrfftw*`，而源码要非前缀的 `rfftw*` 符号），保留 `--enable-mpi --enable-shared --enable-float`；aarch64 下必须加 `--build=aarch64-unknown-linux-gnu`（旧 config.guess 不识别）。
- 上游 `Makefile_gfortran_fftw3`（gfortran/`mpif90`）在本 commit 的 `LDLIBS=-lfftw3_mpi -lsfftw` 与 FFTW2 代码不符，实际需 `-lrfftw_mpi -lrfftw -lfftw_mpi -lfftw -lm -ldl`；FFLAGS 需补 `-fopenmp`（`particle_mesh_threaded.f90` 直接调用 `omp_get_thread_num`）。
- gfortran 12 移除了 GNU `time()` 内建，`timers.f90` 的 `call time(t)` 需改为 `call date_and_time(t)`（上游后续 commit a943e3a 同样改法）。
- FFTW2 装到 /usr/local 前缀，运行时需 `echo /usr/local/lib > /etc/ld.so.conf.d/fftw2.conf && ldconfig` 才能让动态链接器找到共享库。
<!-- /oe-app-note:auto -->
