---
app: openjdk
---
# openjdk 升级注意点

## 构建方式
- 直接下载 OpenJDK 官方二进制包（当前是 Early Access）：
  `jdk${主版本}/${build}/GPL/openjdk-${主版本}-ea+${build}_linux-${BUILDARCH}_bin.tar.gz`；
- `BUILDARCH` 由 `TARGETARCH` 映射为 `x64` / `aarch64`。

## 已知坑
- 版本号是 `28+24` 形式，URL 要拆成主版本与 build 两段；只替换其中一段会 404。
- Early Access 的旧 build 会从 download.java.net 下线；目标 build 不存在时，
  改用该主版本当前可下载的 EA build，并在 `assumptions` 里说明。
- 下载后只需要 `/usr/local/java`，运行阶段别丢 `JAVA_HOME` / `PATH`。

## 验证
- `java -version`；tests/test.sh 存在时以其为准。

<!-- oe-app-note:auto:28.25/24.03-lts-sp4 -->
## 自动沉淀：28.25 / 24.03-lts-sp4

openjdk 版本目录名用 '.' 分隔（如 28.25），而 java --version 运行时报告 '28-ea+25-xxxx' 解析为 '28+25'；test.sh 比较前须把 EXPECTED_VERSION 的 '.' 替换为 '+'，否则版本校验在两架构都会失败。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:28.26/24.03-lts-sp4 -->
## 自动沉淀：28.26 / 24.03-lts-sp4

## 28.26 新发现（源码构建路线）

- **二进制缺位**：GitHub 已存在 `jdk-28+26` 源码 tag，但 download.java.net 的 EA 二进制 `jdk28/26/GPL/openjdk-28-ea+26_linux-{x64,aarch64}_bin.tar.gz` 尚未发布。这种“源码 tag 已出、官方二进制未出”的版本必须走源码构建，不能沿用二进制下载。
- **boot JDK**：构建 JDK 28 用 N-1 即 JDK 27，取官方 GA 二进制 `jdk27.0.1.1`（源码 `DEFAULT_ACCEPTABLE_BOOT_VERSIONS="27 28"`）。
- **版本字符串坑**：从 GitHub tag tarball（无 git 历史）构建时，configure 默认得到 `28-internal+26-adhoc...`，对不上 test.sh 期望的 `28+26`。必须显式传 `--with-version-build=26 --with-version-pre=ea --without-version-opt` 才能得到 `28-ea+26`。
- **依赖坑**：即便 `--enable-headless-only`，configure 仍强制要求 `cups-devel`；还需 `diffutils`（DIFF 工具）、`m4`；工具链为 gcc/g++/make/autoconf 及 freetype/fontconfig/alsa。
- **产物路径**：`make images` 产物在 `build/<config>/images/jdk`，用 `cp -r .../. /opt/java/` 摊平为 `JAVA_HOME`。
- **构建耗时**：16 核 / 31GB 下 `make images` 约 15–20 分钟；boot JDK 约 224MB、源码 tarball 约 120MB。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:29.0/24.03-lts-sp4 -->
## 自动沉淀：29.0 / 24.03-lts-sp4

## JDK 29 build-0 升级新发现

- `jdk-29+0` 是 release 更新前的 tag：直接用该 tag 源码构建，`DEFAULT_VERSION_FEATURE` 仍是 28。JDK 29 的正确源码起点是 release-update 提交 `1ebda66cde734ba07e2d83de9d66d28dbfa08172`（`8396522: Start of release updates for JDK 29`），该提交才把 FEATURE 设为 29、classfile 设为 73、javac source/target 设为 29。
- 该版本 download.java.net 尚无任何 29 EA 二进制（jdk29/0、jdk29/1 均 404），必须源码构建；boot JDK 沿用 27.0.1.1 GA（该提交 `DEFAULT_ACCEPTABLE_BOOT_VERSIONS="27 28 29"`）。
- **build 0 版本号会被隐藏**：configure 把 `--with-version-build=0` 解释为无 build，运行时只报 `29-ea`，没有 `+0`，与版本目录 `29.0`（期望 `29+0`）对不上。configure 之后需把 `build/*/spec.gmk` 的 `VERSION_BUILD` 设为 `0`、`VERSION_STRING` 设为 `29-ea+0`，再 `make images`；该修改与架构无关。
- 依赖与 28.26 相同（gcc/g++/make/autoconf/diffutils/m4/cups-devel/freetype/fontconfig/alsa/libffi 等）；16 核容器内 `make images` 约 5 分钟。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:29.1/24.03-lts-sp4 -->
## 自动沉淀：29.1 / 24.03-lts-sp4

## 29.1 新发现

- 上游 `jdk-N+M` tag 的 `make/conf/version-numbers.conf` 中 `DEFAULT_ACCEPTABLE_BOOT_VERSIONS` 通常覆盖 N-2..N（29.1 为 `27 28 29`），可继续沿用 JDK 27 GA boot JDK；升级时先查该文件确认，不要盲目替换 boot JDK。
- `download.java.net/java/GA/jdkN/M/...` 404 不代表没有 EA 二进制，`.../java/early_access/jdkN/M/GPL/openjdk-N-ea+M_linux-{x64,aarch64}_bin.tar.gz` 可能已发布；选择 source/binary 前两条路径都探测。
- 从 tag/commit tarball 构建时显式传 `--with-version-build=M --with-version-pre=ea --without-version-opt` 即可得到 `N-ea+M`；spec.gmk 的版本归一化 sed 应使用 `${VERSION#*.}`，不要硬编码 build 号。
- 16 核/30GB 下从零 `docker build` 全量源码构建约 5 分钟。
<!-- /oe-app-note:auto -->
