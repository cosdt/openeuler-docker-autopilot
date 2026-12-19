# 测试用例重构方案

> 状态：方案稿（尚未实施）  
> 范围：`tests/` 下全部测试与 `tests/conftest.py`  
> 目标：在不削弱测试覆盖的前提下，降低重复与维护成本，让测试分层、导入方式和契约断言更可预测

---

## 1. 结论

可以重构，但不建议一次性重写。

当前测试套件约 4 万行、1,692 个用例，主体逻辑测试是有价值的；主要问题集中在**共享 helper 重复、slow 分层靠源码正则猜测、大文件职责混杂、契约断言脆弱**。建议采用分批、渐进的方式：

1. 先解决明确的缺陷并建立可对比的基线；
2. 抽取共享 helper 与公共 fixture；
3. 再按职责拆分超长测试文件；
4. 最后整理 workflow / prompt / 文档类契约测试。

每个阶段可独立提交和回滚，不改变被测业务代码。

---

## 2. 现状扫描

| 指标 | 数值 |
|------|------|
| 测试文件 | 97 个 |
| 总行数 | 39,888 行 |
| 收集到的用例 | 1,692 个（README 记录为 1,599，已过期） |
| 快速层 / slow 层 | 1,052 / 640 |
| 超过 1,000 行的文件 | 8 个，约占全部测试代码的 1/3 |
| 最大文件 | `tests/test_generation_pipeline.py`，3,068 行 |

### 2.1 超长文件

| 文件 | 行数 |
|------|------|
| `tests/test_generation_pipeline.py` | 3,068 |
| `tests/test_native_validation.py` | 1,972 |
| `tests/test_agent_runtime.py` | 1,725 |
| `tests/test_native_repair.py` | 1,466 |
| `tests/test_new_image_workflow.py` | 1,294 |
| `tests/test_upgrade_scan.py` | 1,201 |
| `tests/test_phase1_cli.py` | 1,172 |
| `tests/test_upgrade_audit.py` | 1,115 |
| `tests/test_issue_lifecycle.py` | 1,082 |
| `tests/test_target_contract.py` | 1,062 |

---

## 3. 主要问题

### 3.1 共享 helper 大量重复

- `_task()` 在 9 个文件中有逐字相同的副本。
- `_git()` 至少有 5 个副本；`_config()`、`_production_config()` 各有 3 个副本。
- `_workflow()`、`_trigger()`、`_squash()` 在多个 workflow 测试文件中重复定义。
- `StubAgent`、`RecordingRunner`、`_completed()` 及构造假 `subprocess.CompletedProcess` 的代码分散在多处。

AST 比对结果：**32 组相同函数体，共 100 份拷贝**。

### 3.2 slow 分层靠扫描源码正则，存在误判

`tests/conftest.py` 用正则扫描测试模块源码：

```python
_SLOW_MODULE_RE = re.compile(
    r"\bsubprocess\b|\bos\.symlink\b|/bin/sh|\bshutil\.which\b"
)
```

只要模块源码里出现这些字样，整个模块的全部用例都会被标为 `slow`，排除在 PR 快速层之外。结果是：

- `test_new_image_workflow.py` 的 51 个用例仅因为文件头有 `import subprocess` 被判 slow。
- `test_kunpeng_test_contract.py` 的 29 个用例仅因为测试数据里出现 `#!/bin/sh` 被判 slow。
- `test_collect_failed_logs.py` 的 16 个用例仅因为日志样例包含 `/bin/sh -c` 被判 slow。
- 类似文件还包括 `test_build_fix_feedback.py`、`test_runner_preflight.py` 等。

合计 **9 个模块、139 个用例**实际不启动进程却被排除在快速层外。

另一个问题是 `tests/conftest.py` 通过硬编码 nodeid 列表跳过需要知识库的 3 个用例，重命名测试后就会失效：

```python
_KNOWLEDGE_BASE_TESTS = frozenset(
    {
        "tests/test_generation_pipeline.py::...",
        ...
    }
)
```

### 3.3 导入和路径处理不统一

- 测试中有 693 处函数内 `import scripts...`，顶部导入只有 479 处。
- 37 个文件各自 `sys.path.insert(...)`，部分使用相对路径，例如 `tests/test_parse_issue.py` 中的 `sys.path.insert(0, "scripts/harness")`，从仓库根目录以外启动 pytest 会失败。
- 函数内导入可能是有意避免模块导入副作用，因此不宜无差别地全部上移；需要统一为 fixture / helper，并保留必要的隔离说明。

### 3.4 平台兼容性隐患

Windows 本地执行 `python -m pytest -m "not slow"` 的结果为 **975 通过、67 失败**，多数失败来自测试默认 Linux 与 UTF-8 环境：

| 问题 | 数量 |
|------|------|
| `read_text()` 未指定编码（31 个文件） | 236 处 |
| 硬编码 `/tmp/` | 46 处 |
| `.chmod(...)` | 38 处 |
| `os.symlink` | 1 处 |

CI 运行在 Linux 上，暂未暴露；但会影响 Windows 本地开发。另外 `.github/workflows/unit-tests.yml` 注释记录了 main 上全量套件存在 **11 个既有失败（测试间状态污染）**，若仍存在，应作为重构前置项先确认或修复。

### 3.5 文档 / Prompt / Workflow 字符串断言脆弱

- `tests/test_shared_agent_prompts.py`：46 个用例、613 行，大量对中文 Markdown 片段做子串断言。
- 涉及 `.github` 和 YAML 解析的测试约 400 个，存在整段 YAML 文本匹配、列表全等、步骤顺序断言。

这些测试守的是重要契约（runner 标签、不模拟架构、身份策略等），价值应保留，但可以改为数据驱动并只断言真正的不变量。

### 3.6 实际缺陷：重复定义的测试函数

`tests/test_new_image_workflow.py` 中 `test_native_jobs_use_exact_self_hosted_labels_and_no_emulation_actions` 定义了两次：

- 第 379–417 行
- 第 970–1008 行

两处函数体完全相同（39 行）。后定义覆盖先定义，前一个永远不会被收集执行，应直接删除或合并。

---

## 4. 目标结构

第一阶段尽量保持现有测试文件路径不变，先新增共享层：

```text
tests/
  conftest.py              # 路径初始化、公共 fixture、显式 marker 规则
  helpers/
    __init__.py
    tasks.py               # base_task / oe_task / oe_upgrade_task
    git.py                 # git(), init_git_repo(), workspace builders
    agents.py              # StubAgent, payload builders
    runtime.py             # RecordingRunner, completed()
    workflows.py           # load_workflow(), trigger(), squash(), find_step()
  fixtures/
    sample-issue.md
  test_*.py                # 第一阶段保持原路径，后续按需拆分
```

slow 分层改为显式声明：

- 纯逻辑测试默认属于快速层；
- 真正需要进程、git、docker 的模块在文件顶部声明 `pytestmark = pytest.mark.slow`；
- 知识库相关用例使用 `@pytest.mark.requires_knowledge_base`，删除 conftest 中的 nodeid 硬编码；
- 在 `pytest.ini` 注册所有自定义 marker。

---

## 5. 分阶段实施方案

### 阶段 0：修缺陷、建基线（0.5~1 天）

1. 删除 `tests/test_new_image_workflow.py` 中重复定义的前一个同名测试（或合并保留一份）。
2. 导出当前测试基线，后续每阶段对比，确保没有用例悄悄丢失：

   ```bash
   python -m pytest --collect-only -q > before.txt
   ```

3. 重写 `tests/conftest.py` 的分层逻辑：去掉源码正则扫描和硬编码 nodeid，改为显式 marker；先为确实启动进程的模块加 `slow`。
4. 在 Linux 上确认 workflow 注释中提到的 11 个既有失败是否仍存在，归类为“状态污染”或“过期断言”，决定修复或显式标记。
5. 同步更新 `README.md` 与 `.github/workflows/unit-tests.yml` 注释中的用例数量。

**收益**：约 139 个误标 slow 的用例进入快速层；PR 门禁行为可预测；移除重复测试。

### 阶段 1：抽取共享 helpers 与 fixture（1~2 天）

新增 `tests/helpers/` 并收拢：

| helper 模块 | 收拢内容 |
|-------------|----------|
| `tasks.py` | 合并 9 份 `_task()`，以及 `_oe_task()`、`_oe_upgrade_task()`，支持 `overrides` 参数 |
| `git.py` | 合并 `_git`、`_git_init`、`_make_repo`、`_init_repo` |
| `agents.py` | 合并 `StubAgent` 及各 payload builder |
| `runtime.py` | 合并 `RecordingRunner`、`completed()` |
| `workflows.py` | 合并 `_workflow`、`_action`、`_trigger`、`_squash`、`_job_text` |

`tests/conftest.py` 中：

- 统一把 `PROJECT_ROOT`、`scripts/harness`、`scripts/utils` 加入 `sys.path`，删除 37 个文件里各自的 `sys.path.insert`；
- 提供 `project_root`、`workflow_loader` 等 session 级 fixture；
- 统一通过 `tests.helpers` 导入（配合 `tests/__init__.py` 或把 `TESTS_DIR` 加入 `sys.path`）。

可以先增加一个简单的收集健康检查，例如用 AST 检查单个文件内是否存在重复的 `test_*` 函数名，避免再次出现静默覆盖。

**注意**：函数内导入不要一次性大规模上移。按文件逐步处理；涉及模块重载、环境变量、导入隔离的用例保持原样，并补充原因注释。

### 阶段 2：拆分大文件（2~4 天，按文件逐个提交）

按职责拆分，不按行数机械切割。示例：

- `test_generation_pipeline.py`（3,068 行）
  - `test_generation_prompt_builders.py`：prompt 组装与契约注入
  - `test_generation_testcase_loop.py`：testcase creator / QA 往返、证据流
  - `test_generation_gate_and_repair.py`：门禁、修复循环、失败诊断
  - `test_generation_pipeline_outcomes.py`：多轮结果、超时、异常收敛
- `test_native_validation.py`（1,972 行）
  - `test_native_docker_runner.py`
  - `test_native_image_identity.py`
  - `test_native_build.py`
  - `test_native_validation_results.py`
- `test_agent_runtime.py`（1,725 行）
  - scratch / 磁盘预算
  - 进程调用与超时
  - agent 循环与结果解析
  - opencode 配置
- `test_native_repair.py`（1,466 行）
  - 证据收集 / 修复计划 / 执行与验证 / 分支回退
- `test_new_image_workflow.py`（1,294 行）
  - workflow YAML 断言移到 `tests/contracts/workflows/`
  - 行为测试保留在原文件

每次拆分单独提交或单独 PR，便于 review 与回滚。

### 阶段 3：治理脆弱的契约测试（1~2 天）

1. 将 workflow 解析、文档链接、Prompt 规则测试归入独立目录或 marker（如 `tests/contracts/`），定位清晰，仍默认运行。
2. Prompt 字符串测试改为数据驱动。例如：

   ```python
   PROMPT_RULES = [
       ("image-creator.md", ["source_repo_url", "不可变", "checksum"], ["固定 UID"]),
       # ...
   ]

   @pytest.mark.parametrize("filename,required,forbidden", PROMPT_RULES)
   def test_prompt_contract(filename, required, forbidden):
       ...
   ```

   可将 46 个零散用例收敛为十来条参数化用例，失败时直接指出缺失或禁止的规则。
3. Workflow 测试优先断言真正的不变量：
   - 保留：runner 标签、权限、是否使用 QEMU、关键脚本入口、依赖关系；
   - 减少：无关步骤顺序、完整列表全等、整段 YAML 文本匹配。
   - 统一通过 `workflows.py` 的辅助函数读取，如 `find_step(job, name)`、`assert_step_uses(...)`。
4. 混合的 `unittest.TestCase`（42 个类、11 个 `tearDown`，约 22 个文件使用 `tempfile`）按“改到哪个文件顺手转换”的方式逐步迁移为 pytest 函数 + `tmp_path`，不做一次性全量转换。
5. 平台兼容性（可选，优先级较低）：统一 `encoding="utf-8"`，用 `tmp_path` 替代硬编码 `/tmp`，对依赖 POSIX 的测试加平台 skip 或 `slow`。

---

## 6. 执行原则

- 不为减少行数合并断言或削弱覆盖。
- 不一次性全仓移动文件：先收 helper，再拆文件，降低 git blame 与 review 成本。
- 在没有 Linux 绿基线前不开始大批量改动。
- 不把有导入副作用的模块机械地搬到顶部导入。
- 每个阶段独立提交，不混入业务功能变更。

---

## 7. 验收标准

每个阶段结束时应满足：

1. 用 `pytest --collect-only` 对比 nodeid，除明确删除的重复测试外无丢失；
2. Linux 上 `python -m pytest -m "not slow"` 快速层通过，耗时不明显上升；
3. 全量测试数量与通过情况相对基线一致或改善；
4. 新增或修改的测试遵循统一的 helper / fixture 与显式 marker 约定。

---

## 8. 工作量预估

| 范围 | 预估 | 说明 |
|------|------|------|
| 阶段 0 + 阶段 1 | 约 2 天 | 风险最低、见效最快：去重、误标 slow、路径 hack、重复测试 |
| 增加到阶段 2 | 再加 2~4 天 | 测试结构明显改善，适合拆成多个 PR |
| 全部完成（含阶段 3） | 约一周 | 建议分 PR 推进，不一次性合并 |
