<!-- oe-app-note:auto:2.3.01/24.03-lts-sp4 -->
## 自动沉淀：2.3.01 / 24.03-lts-sp4

- 已在 aarch64 + openEuler 24.03-LTS-SP4 实际构建验证：gcc-gfortran 12.3.1 / OpenMPI 4.1.5 下执行 `make hycom ARCH=generic-gnu-relo TYPE=mpi` 成功，`-fallow-argument-mismatch` 必需（否则 MPI 参数类型不匹配告警升级为错误）。
- 固定 tag 2.3.01 当前指向 commit e9301789916cc2ba25b21b370d949407eab9b19d，用该 SHA checkout 可复现。
- 运行入口冒烟测试可用 `timeout 8 hycom < /dev/null`：无输入时会打印 `xcspmd: error reading patch.input` 并正常退出（exit 0），可证明二进制可执行且 MPI 初始化正常，不需要真实强迫场数据。
<!-- /oe-app-note:auto -->
