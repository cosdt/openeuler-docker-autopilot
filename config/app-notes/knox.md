<!-- oe-app-note:auto:2.1.1/24.03-lts-sp4 -->
## 自动沉淀：2.1.1 / 24.03-lts-sp4

Knox 2.1.x 上游 gateway-docker Dockerfile 在 2.1.0 与 2.1.1 间完全一致，仍以 JDK8 为运行环境；openEuler 基础镜像不含 Java，必须安装 java-1.8.0-openjdk-devel 并设置 JAVA_HOME（Hadoop 脚本依赖）。构建主要耗时在 Hadoop 3.4.1 包（约 928MB）和 knox zip（约 154MB）。`gateway.sh start` 会后台启动并让 PID1 退出，容器随之中止，这是原有 CMD 行为，升级时保持不改。
<!-- /oe-app-note:auto -->
