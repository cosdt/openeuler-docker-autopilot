<!-- oe-app-note:auto:6.0/24.03-lts-sp4 -->
## 自动沉淀：6.0 / 24.03-lts-sp4

## CMAQ 6.0 修复经验
- `bldit_cctm.csh` 的第二个参数是编译器版本（compilerVrsn），不是化学机制；机制需修改脚本内 `setenv Mechanism`，否则会误生成 `gcc<mech>` 编译器串且仍使用默认 cracmm3。
- v6.0 构建产物为 `BLD_CCTM_v6_gcc_<mechanism>/CCTM_v6.exe`，不是 v55 的 `.cmaq`。
- openEuler 24.03 的 `netcdf-devel` 只提供 `libnetcdf.so`，而 `config_cmaq.csh` 检查 `libnetcdf.a`，需额外安装 `netcdf-static`。
- `config_cmaq.csh` 的 `*_gcc` 路径是占位符，镜像内需替换为实际 ioapi/netcdf/netcdff/openmpi 路径，否则文档中的构建命令会失败。
- 本仓库没有 tests/test.sh，本次未能新增测试脚本；usage 以 CMAQv6.0_9Oct2026 上游脚本为准。
<!-- /oe-app-note:auto -->
