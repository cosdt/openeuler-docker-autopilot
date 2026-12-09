<!-- oe-app-note:auto:11.0.1/24.03-lts-sp4 -->
## 自动沉淀：11.0.1 / 24.03-lts-sp4

- dotnet 补丁版本沿用同一 URL 布局（dotnetcli.azureedge.net/dotnet/.../Runtime/<ver>/...），x64 与 arm64 tarball 均存在，升级只需改 VERSION；属 binary 安装，无需源码编译/aarch64 patch。
- 手动容器重放主 RUN 时必须显式传入 `TARGETARCH` 与 `VERSION`（BuildKit 构建时会自动提供 ARG），否则 BUILDARCH 为空导致 curl 404。
- libicu 由 openEuler OS 仓库直接提供（如 74.1-5.oe2403sp4），无需 `yum update`。
<!-- /oe-app-note:auto -->
