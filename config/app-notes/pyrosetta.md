<!-- oe-app-note:auto:2026.34/24.03-lts-sp4 -->
## 自动沉淀：2026.34 / 24.03-lts-sp4

## PyRosetta 升级经验
- 版本 tag 采用每周格式 `v<year>.<week>-dev<num>`，契约未给 tag 时用 `git ls-remote --tags https://github.com/RosettaCommons/rosetta.git | grep 2026.<week>` 解析；2026.34 对应 `v2026.34-dev62287`（commit `de92a3c0`）。
- 相邻周版本间 `source/src/python/PyRosetta/build.py` 与 `src/setup.py` 通常不变，可先 diff 两者；若不变则升级基本只需换 tag，无需改构建参数。
- `build.py` 会自行调用 `source/version.py` 生成 `source/.version.json`，`--create-package` 再复制成 `version.json`，无需额外传 `--version`。
- `build.py` 通过 `curl` 下载并用 `tar`/`xz` 解压 LLVM 6.0.1 与 Clang 源码（还需 `ca-certificates`）；这些工具虽可能被间接带入，建议显式安装。
- 带 submodule 的浅克隆体积约 20G，随后还要编译 LLVM+Binder+全量 Rosetta，构建机需预留远大于 30G 的磁盘与大内存，否则 `docker build` 会因空间/内存失败。
- `--binder-llvm-options` 依赖 GCC 12 头文件路径 `/usr/include/c++/12/<gcc -dumpmachine triplet>`；该写法在 x86_64 与 aarch64 openEuler 上均成立，保持架构无关。
<!-- /oe-app-note:auto -->
