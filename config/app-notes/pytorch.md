<!-- oe-app-note:auto:2.15.0/24.03-lts-sp4 -->
## 自动沉淀：2.15.0 / 24.03-lts-sp4

torchvision 从 0.29 起对 torch>=2.14 做 ABI 稳定性保证，后续 torch 升级无需同步升级 torchvision；升级 torch 时若对应 torchvision 主版本未发布，应取 0.29 系列最新补丁（当前 0.29.2）。torch 2.15.0 要求 setuptools>=77.0.3，由 pip 从 PyTorch 索引自动拉取即可，无需预装。openEuler 24.03-lts-sp4 自带 python3.11、glibc 2.38 满足 manylinux_2_28 轮子要求。
<!-- /oe-app-note:auto -->
