<!-- oe-app-note:auto:9.6.0/24.03-lts-sp4 -->
## 自动沉淀：9.6.0 / 24.03-lts-sp4

Elasticsearch 官方 tar 下载地址 artifacts-no-kpi.elastic.co/downloads/elasticsearch/elasticsearch-<ver>-linux-{x86_64,aarch64}.tar.gz 在 9.6.0 对两架构均可用（HTTP 200），采用 binary 安装即可，无需源码编译。9.6.0 tarball 仍包含 jdk/ 与 modules/x-pack-ml/platform/linux-<arch>/bin/，旧权限 chmod 列表继续适用；bin/elasticsearch 会优先使用 lib/tools/server-launcher/server-launcher，旧权限方案会将其设为 0444 从而回退到 Java 启动器，这是既有 9.5.x 行为且节点启动正常，若需启用原生启动器可改为按 tar 执行位保留（find -perm /111）。上游 9.6.0 将 jar 去重从 shell ln 换成 util-linux-core 的 hardlink，属可选镜像瘦身步骤，非构建/运行必需，按最小结构差异未引入。单机启动需 discovery.type=single-node，容器内 9200 就绪即可，主机 vm.max_map_count/文件描述符偏低只会告警不影响单节点启动。
<!-- /oe-app-note:auto -->
