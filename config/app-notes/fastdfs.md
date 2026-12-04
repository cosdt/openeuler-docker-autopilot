<!-- oe-app-note:auto:6.18.2/24.03-lts-sp4 -->
## 自动沉淀：6.18.2 / 24.03-lts-sp4

## FastDFS 6.18.2 依赖版本

- fastdfs 6.18.2 的 `INSTALL` 与 `HISTORY` 明确要求 `libfastcommon V1.0.89`、`libserverframe V1.2.16`；`V1.0.75/V1.2.5` 是 6.12.2 的组合。
- 用旧依赖构建 6.18.2 会报 `IPV4_ADDRESS_SIZE` / `IPV6_ADDRESS_SIZE` / `FC_BYTES_ONE_MB` 未声明（libfastcommon 过旧）以及 `sf_service_init_ex2` 参数数量不匹配（libserverframe 1.2.16 才新增 `need_shrink_task_buffer`），`make.sh` 不返回非零退出码，容易误判为成功。
- openEuler 24.03-LTS-SP4 EPOL 仅提供 libfastcommon 1.0.72 / libserverframe 1.2.2，均不够新，必须源码构建 1.0.89/1.2.16 两个 tag。
- `fdfs_storaged` / `fdfs_trackerd` 无 `--version`，只有 `--help` 打印用法；版本断言应走 upstream 证据，镜像内做上传下载等功能断言。
<!-- /oe-app-note:auto -->
