<!-- oe-app-note:auto:1.2.0/24.03-lts-sp4 -->
## 自动沉淀：1.2.0 / 24.03-lts-sp4

SIMULATeQCD v1.2.0 的 CMakeLists 会无条件 set(CMAKE_CUDA_ARCHITECTURES ${ARCHITECTURE})，命令行 -DCMAKE_CUDA_ARCHITECTURES 会被覆盖；要生成 PTX 必须替换 CMakeLists 中的 -arch=sm_${ARCHITECTURE} 为 --generate-code。另：rhmc 默认参数路径为运行目录下的 ../parameter/tests/rhmcTest.param，构建目录应放在源码树内（SIMULATeQCD/build），否则 ../parameter 与 rat_file 相对路径找不到。
<!-- /oe-app-note:auto -->
