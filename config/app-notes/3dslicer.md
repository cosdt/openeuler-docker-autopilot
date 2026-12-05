<!-- oe-app-note:auto:5.12.4/24.03-lts-sp4 -->
## 自动沉淀：5.12.4 / 24.03-lts-sp4

## 3dslicer 5.12.4 修复补充
- `build-CTKAppLauncher.sh` 与 `build-Slicer.sh` 仅在 `$source_dir` 不存在时才 clone；可在 Dockerfile 中先把仓库 clone 到脚本预期的目录并 checkout 固定 commit，脚本会直接复用，无需改脚本即可固定版本。
- 复用系统 TBB 时需让 `build-Slicer.sh` 的硬编码路径 `/opt/tbb-install/lib64` 可解析：`mkdir -p /opt/tbb-install && ln -s /usr/lib64 /opt/tbb-install/lib64`，即可跳过 oneTBB 源码构建。
- Slicer `v5.12.4` tag 对应上游 commit `4e21c19d8360242d88d6ca2490bf52400441b8e1`（`git ls-remote` 可核对），后续可用上面的预克隆方式固定。
<!-- /oe-app-note:auto -->
