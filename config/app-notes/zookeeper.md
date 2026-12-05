<!-- oe-app-note:auto:3.10.0/24.03-lts-sp4 -->
## 自动沉淀：3.10.0 / 24.03-lts-sp4

## ZooKeeper 3.10.0 JDK 注意事项
- ZooKeeper 3.10.0 最低要求 JDK17（release-notes ZOOKEEPER-5039），openEuler 24.03-LTS-SP4 中 `yum install java` 只会解析到 java-11，必须显式安装 `java-17-openjdk-headless`，否则启动报 UnsupportedClassVersionError。
- 同时设置 `dataDir=/var/lib/zookeeper/data` 与 `dataLogDir=/var/lib/zookeeper/data-log`，才能与文档中的挂载路径一致。
<!-- /oe-app-note:auto -->
