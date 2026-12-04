<!-- oe-app-note:auto:0.7.0/24.03-lts-sp4 -->
## 自动沉淀：0.7.0 / 24.03-lts-sp4

- Celeborn worker 默认按 `celeborn.worker.storage.baseDir.number=16` 使用 `/mnt/disk1` 至 `/mnt/disk16` 保存 shuffle 数据；非 root 镜像除 `logs`/`pids` 外还需预创建这些目录并授权给运行用户，否则磁盘读写检查会失败，master 能启动但 worker 无法完成 shuffle 写入。
- 该仓库当前没有 `tests/test.sh`，无法从测试脚本推导 usage；不要凭空编造测试命令。
<!-- /oe-app-note:auto -->
