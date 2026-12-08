---
app: maven
---
# maven 升级注意点

## 构建方式
- 现有镜像通过 `yum install -y maven` 安装发行版包，再加 `entrypoint.sh`；
  镜像里的版本由 openEuler 仓库决定，**不受 ARG 控制**。

## 已知坑
- 想真正固定到清单版本（如 3.10.1）时，需要改成从 apache 归档下载
  `apache-maven-${VERSION}-bin.tar.gz` 并解压，而不是继续 `yum install maven`；
  否则目录名/`meta.yml` 声明 3.10.1，镜像里却还是仓库自带版本。
- 旧文件有 `yum update -y`，生成时不要新增全量升级。
- `entrypoint.sh` 是应用级文件，升级时保持原样复制。

## 验证
- `mvn -version` 的输出必须与目录版本一致；tests/test.sh 存在时以其为准。

<!-- oe-app-note:auto:3.10.3/24.03-lts-sp4 -->
## 自动沉淀：3.10.3 / 24.03-lts-sp4

- Maven 3.10.3 只有 GitHub tag，archive.apache.org / dlcdn 尚无对应二进制，必须从源码构建，并用上一已发布版本（3.10.2）作为 bootstrap。
- 源码构建命令 `-DdistributionTargetDir=/opt/apache-maven-${VERSION} -DskipTests -Dmaven.javadoc.skip=true clean package` 在 openEuler 24.03-lts-sp4 + JDK8 下约 1 分钟完成，无需额外依赖。
- 无需 ARM 源码补丁（纯 Java，架构无关）；bootstrap 只需能下载到的已发布版本即可。
<!-- /oe-app-note:auto -->
