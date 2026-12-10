<!-- oe-app-note:auto:44e6746/24.03-lts-sp4 -->
## 自动沉淀：44e6746 / 24.03-lts-sp4

## bolt 构建经验

- 新版本（44e6746 起）CMake 强制 C++23，openEuler 默认 gcc 12.3 不够用；必须安装 `gcc-toolset-14-gcc-c++` 等并把它加入 `PATH`，否则 conan 依赖 b2/5.3.3 的 `./build.sh --guess-toolset` 会失败。
- 用 `python3 scripts/configure-conan-profile.py`（而非仅 `conan profile detect`）生成 host-profile/build-profile，可得到 gnu23 与绝对编译器路径；该脚本需要先有 conan settings，故保留 `conan profile detect`。
- x86_64 上 boost 1.85 的 charconv 会包含 `<quadmath.h>`，需 `gcc-toolset-14-libquadmath-devel`；aarch64 仓库没有 libquadmath 包，且不定义 `BOOST_HAS_FLOAT128`，因此该包只在 x86_64 安装。
- 依赖全部由 conan 源码编译，耗时很长（本机依赖+bolt 整体约 1 小时以上，bolt 自身约 37 分钟，-j7）；`make export_release` 默认导出 `bolt/main`。
- `scripts/install-bolt-deps.sh` 会 clone bytedance 的 conan-center-index 到 `main`，需要网络可用；构建完成后 `git status` 应为干净（无需 ARM 源码补丁）。
<!-- /oe-app-note:auto -->
