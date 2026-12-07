<!-- oe-app-note:auto:0.9.0/24.03-lts-sp4 -->
## 自动沉淀：0.9.0 / 24.03-lts-sp4

- `bin/livy-server` 只支持 `start|stop|status`，没有 `version` 子命令（传入其它参数会打印 usage 并退出 1）；版本核对应使用 REST `GET /version` 或发行包元数据，不要用 `livy-server --version`。
<!-- /oe-app-note:auto -->
