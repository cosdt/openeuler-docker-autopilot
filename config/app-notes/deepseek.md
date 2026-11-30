<!-- oe-app-note:auto:4745a5e/24.03-lts-sp4 -->
## 自动沉淀：4745a5e / 24.03-lts-sp4

- 上游 requirements.txt 固定 `sympy==1.12`，会迫使 `torch>=2.0` 解析到 2.4.x（torch>=2.5 需要 sympy>=1.13）；同时必须锁 `transformers<5.0`（5.x 需要 torch>=2.6，否则运行时静默禁用 torch）。升级时应显式 `torch==2.4.1` + `transformers<5.0` 得到 coherent 集合。
- `attrdict` 在 Python 3.11 下导入崩溃（`collections.Mapping` 已移除），且该仓库无任何 `.py` 源码使用它，需在 install 前从 requirements.txt 删除（`sed -i '/^attrdict$/d'`）。
- `git clone --depth 1 --branch <sha>` 对 GitHub 任意 commit 会报 `Remote branch not found`，需用全量 clone + `git checkout <full-sha>`（仓库整体约 13MB）。
- `pip install torch` 默认带 CUDA：x86_64 为 +cu121 及 nvidia-*-cu12 依赖（镜像体积大），aarch64 为 CPU wheel；已确认 torch 2.4.1 与 nvidia CUDA 12 依赖均有 manylinux2014_aarch64 wheel，双架构可装。
<!-- /oe-app-note:auto -->
