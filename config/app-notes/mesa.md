<!-- oe-app-note:auto:25.3.4/24.03-lts-sp4 -->
## 自动沉淀：25.3.4 / 24.03-lts-sp4

Mesa 25.3.4 上游源码包 `mesa-25.3.4.tar.xz` 的实际 SHA256 为 `3a0fc6ec070b45ae25dc2ccb5e52fae1d89141f7c39c4a91fe4eaa80dfff9deb`（取自 archive.mesa3d.org）。openEuler 24.03-LTS-SP4 的 dnf 仓库已提供构建工具：`meson-1.11.1`、`ninja-build-1.13.2` 位于 everything 仓库，`python3-mako-1.2.4` 位于 OS 仓库，均可在 aarch64/x86_64 获取，无需 pip。mesa-25.3.4 的 `subprojects/wayland-protocols.wrap` 固定为 wayland-protocols 1.41（source_hash 2786b6b1...），因此现有 fallback URL 指向 1.41 是正确的，升级 Mesa 时须同步更新 fallback 版本。
<!-- /oe-app-note:auto -->
