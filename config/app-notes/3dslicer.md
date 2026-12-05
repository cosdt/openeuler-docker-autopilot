<!-- oe-app-note:auto:5.12.4/24.03-lts-sp4 -->
## 自动沉淀：5.12.4 / 24.03-lts-sp4

## 本次新增
- 在只能修改 Dockerfile 的场景下，可先把 AppLauncher 预克隆到脚本约定的 `$script_dir/CTKAppLauncher` 并 checkout 固定提交 `a37ad37c06e6fb4fc203434787f8bbffb52749bb`，脚本检测到目录已存在便跳过 `git clone` 默认分支，从而无需改脚本即可固定启动器版本。
- 仓库仍无 `tests/test.sh`，usage 只能沿用 README 中已验证的 `./Slicer` 启动方式；dcmqi 0.4.0 在 aarch64 仅以 sdist 哈希放行，仍需 native validation 确认可执行功能。
<!-- /oe-app-note:auto -->
