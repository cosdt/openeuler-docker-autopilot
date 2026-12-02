<!-- oe-app-note:auto:5.4.2.1/24.03-lts-sp4 -->
## 自动沉淀：5.4.2.1 / 24.03-lts-sp4

- 上游 `v5.4.2.1` 为 annotated tag：`git ls-remote` 显示 tag 对象 `9bd0639aab2699195c06aa927965a4f57840de11`，实际 peel 后 commit 为 `809f09b611e8da52b377481c14db575bf2625fad`；若需按 commit 固定，应使用 peel 后的 SHA。
- 该版本内部 `HS_VERSION` 仍为 `5.4.2`，`hs_version()` 返回形如 `5.4.2 <build-date>`，不能断言输出精确等于 `5.4.2.1`。
- `hs_scan()` 的回调返回非 0 会以 `HS_SCAN_TERMINATED(-3)` 结束扫描，冒烟测试中应回调返回 0 并自行记录是否命中。
<!-- /oe-app-note:auto -->
