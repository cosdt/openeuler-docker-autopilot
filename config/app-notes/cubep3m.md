<!-- oe-app-note:auto:421d8f2/24.03-lts-sp4 -->
## 自动沉淀：421d8f2 / 24.03-lts-sp4

cubep3m 的 source_threads 使用单精度 FFTW2。FFTW 2.1.5 必须在 configure 中同时给 --enable-float 与 --enable-type-prefix 才会生成 s 前缀的单精度库名（libsfftw/libsrfftw/lib{s,src}fftw_mpi）；只给 --enable-float 会产出不带前缀的 librfftw/libfftw 名字，导致运行时链接断言（libsrfftw_mpi/libsfftw_mpi）失败。LDLIBS 应对齐上游 Makefile_fftw2 的 `-lsrfftw_mpi -lsrfftw -lsfftw_mpi -lsfftw -lm -ldl`。该版本已无 Makefile_gnu_sfftw2，需改用 Makefile_gfortran_fftw3（mpif90），并把 FFLAGS 首行替换为 -fopenmp -cpp。
<!-- /oe-app-note:auto -->
