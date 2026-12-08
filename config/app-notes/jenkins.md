---
app: jenkins
---
# jenkins 升级注意点

## 构建方式
- 多阶段：builder 下载 Maven，`git clone -b jenkins-${VERSION}` 后
  `mvn spotless:apply && mvn clean install -Dmaven.test.skip=true`；
- 运行阶段只复制 `war/target/jenkins.war`，基于 Java 21 运行。

## 已知坑
- 版本号是 `2.591` 这类 LTS 线，tag 形如 `jenkins-2.591`，不要补 `v`。
- 旧文件运行阶段有 `dnf update -y`；生成时不要保留/新增全量升级。
- Maven 用的是华为云镜像；镜像里没有目标 Maven 版本时不要改 `MAVEN_VERSION`
  去“凑”，优先保持旧文件可用的版本。
- `mvn spotless:apply` 会改写源码，是上游构建必需步骤，不要删。

## 验证
- `java -jar jenkins.war --version`；tests/test.sh 存在时以其为准。

<!-- oe-app-note:auto:2.592/24.03-lts-sp4 -->
## 自动沉淀：2.592 / 24.03-lts-sp4

aarch64 上 `mvn clean install -Dmaven.test.skip=true` 全量构建约 13 分钟（16 核/31GB），`mvn spotless:apply` 约 2.5 分钟；产物为 `/jenkins/war/target/jenkins.war`（约 53MB，最终名即 jenkins.war，无需改名）。运行阶段仅需 `java-21-openjdk`（无 devel）即可 `java -jar ./jenkins.war --version` 输出 2.592。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:2.593/24.03-lts-sp4 -->
## 自动沉淀：2.593 / 24.03-lts-sp4

- jenkinsci/jenkins 仓库根目录无官方 Dockerfile（`raw.githubusercontent.com/.../jenkins-<ver>/Dockerfile` 返回 404），升级只需改 `VERSION`，构建命令与产物 `war/target/jenkins.war` 跨小版本稳定。
- x86_64（16 核/31GB）`mvn spotless:apply` + `mvn clean install -Dmaven.test.skip=true` 总计约 11 分钟，war 约 51MB；华为云 maven 3.9.6 地址有效可用。
- 容器重放时 docker 不支持容器间 `docker cp`，`COPY --from=builder` 需经宿主机中转；运行阶段 `dnf install java-21-openjdk` 若被中途打断会残留残缺缓存，重跑前需 `dnf clean packages`。
<!-- /oe-app-note:auto -->

<!-- oe-app-note:auto:2.594/24.03-lts-sp4 -->
## 自动沉淀：2.594 / 24.03-lts-sp4

- 2.594 上游仓库仍无根目录 Dockerfile，构建命令与产物 `/jenkins/war/target/jenkins.war` 保持稳定；x86_64 全量 `docker build` 自检通过。
- 实测 `mvn spotless:apply` + `mvn clean install -Dmaven.test.skip=true` 约 10 分钟（x86_64），war 约 51MB。
- tests/test.sh 以非 503 状态判定服务就绪；Jenkins 首次启动未初始化时返回 HTTP 403 即算通过，无需等待完整初始化。
<!-- /oe-app-note:auto -->
