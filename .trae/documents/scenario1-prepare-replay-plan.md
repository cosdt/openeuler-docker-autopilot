# 场景一改造方案：x86 prepare（生成 + 容器逐条重放）→ arm AI replay → 双架构复验

## Context

场景一（新增镜像）当前的 prepare 是**一次性生成 Dockerfile**：`generation_pipeline` 让 `image_creator` / `testcase_creator` / QA 产出文件后，只做确定性门禁和 hadolint，**没有**像场景二 `upgrade_apply.py` 那样把 Dockerfile 指令在真实容器里逐条执行、失败当场重试。第一次真正的构建发生在 round-1 的原生构建，失败后再由 `decide` 的 Fixer 修复。

场景二（`_upgrade_app.yml`）是：`prepare`（x86）生成 + **在 x86 容器里逐条重放并当场修** → `replay-aarch64`（arm，AI 在 arm64 容器里完整重放、修架构差异）→ 双架构原生验证 → 开 PR。

目标：让场景一和场景二对齐，并删除不再需要的 `pipeline_smoke` 冒烟 operation。

已确认的决策：

- 串行链路：prepare(x86, 生成 + 容器逐条重放) → replay-aarch64(arm, AI 重放) → 双架构复验 → 交付。
- arm replay 允许 AI 修改 `Dockerfile` 和 `tests/test.sh`。
- 不单独增加 publish-branch job，也不在 prepare 里推分支：`replay-aarch64` 从 generation artifact 重建工作区；`scenario_one` 在重放结束后由同一个 job 把结果推到中间分支留档。
- replay-aarch64 只有一种流程，不为 `validate_only` 增加特殊步骤。
- prepare 阶段不做 x86 原生构建；原生构建统一放在两次容器重放之后的 round-1。
- 保留 round-1..4 的 decide 修复循环。
- **删除 `pipeline_smoke` operation**（不再需要确定性冒烟路径）。

约束：

- `_create_new_image_rounds.yml` 同时被 `oe_upgrade_worker.yml` 使用，接口必须保持向后兼容。
- `validate_only` 的现有不变量：不写 GitCode（`tests/test_new_image_workflow.py::test_validate_only_jobs_have_no_gitcode_credential_or_write_command`）。
- 工作流里的 Agent 调用必须继续走 `scripts/harness/flow.py`（`test_agent_execution_is_exposed_through_flow_orchestrator`）。

## 删除 pipeline_smoke

删除后 `create_new_images.yml` 只保留四种 operation：

| operation | 是否调 AI | 是否写 GitCode | 说明 |
|---|---|---|---|
| `validate_only` | 是 | 否 | 默认 operation；完整生成 + 验证，停在交付之前。 |
| `scenario_one` | 是 | 是 | 生产入口，从 GitCode Issue 认领并在同一次运行内交付。 |
| `resume` | 视续跑点 | 视续跑点 | 从上一次运行的某一轮或 package 阶段续跑。 |
| `fork_pr` | 否 | 是 | 交付一个已验证的候选。 |

需要删除的内容：

- 工作流：`operation` 选项与默认值、`prepare` 的 smoke 分支、`phase1-smoke-generate` 步骤、仅 smoke 使用的独立 lint 步骤、rounds 里的 `phase1-native-smoke` 分支与 `pipeline_smoke` 条件、`max_rounds` 三元表达式、package 的 `phase1-smoke-candidate` 与 smoke handoff、所有 `pipeline_smoke` 注释/说明。
- Python：`flow.py` 的 `phase1-smoke-generate` / `phase1-native-smoke` 子命令；`generation_pipeline.write_smoke_candidate` / `_require_phase1_task`；`native_validation.validate_native_smoke` 及其专用辅助。
- 测试：删除 `tests/test_smoke_candidate.py`；更新 `test_new_image_workflow.py`、`test_native_validation.py`、`test_generation_pipeline.py`、`test_phase1_cli.py`、`test_shared_harness_facades.py` 中所有 smoke 断言。
- 文档：`README.md` 中 `pipeline_smoke` 的 operation 表、AI Key 说明、部署验证步骤、执行链路图。

## 目标作业图（create_new_images.yml）

```
prepare (x86, AI)
  ├ 生成 Dockerfile + tests + 确定性门禁（现状）
  ├ 【新增】phase1-replay --architecture x86_64 --mode generate
  │   AI 在 x86_64 容器里逐条执行 Dockerfile，失败当场修；可改 Dockerfile / tests
  ├ emit patch（包含生成 + x86 重放的修复）
  └ 上传 phase1-generation-<run>（task-spec / base-sha / changes.patch / 报告）

replay-aarch64 (arm, validate_only / scenario_one，单一流程)
  ├ 下载 phase1-generation
  ├ phase1-replay action：clone master @ base-sha → apply changes.patch（无 GitCode 写）
  ├ flow.py phase1-replay --architecture aarch64 --mode replay
  │   把 incoming patch 提交到本地分支 → AI 在 arm64 容器重放（只修架构差异）
  ├ scenario_one: commit + push 中间分支（run_id 后缀，仅留档/排查）
  └ 上传 phase1-patch1-<run>（round-1 的唯一候选）+ phase1-arm-replay-<run> 证据

round-1..4
  x86_64 ∥ aarch64 原生构建测试 → decide 修复循环
  （不再有 smoke 分支；max_rounds 固定 3）

package-candidate → release → deliver-fork-pr → finalize-trigger-issue
```

关键点：

- 两次容器重放共用同一套 Python 核心：x86 用 `mode=generate`（允许较宽修复），arm 用 `mode=replay`（只修架构差异）。
- **`_create_new_image_rounds.yml` 不需要改接口**，只删除 smoke 分支。arm replay 直接产出 round-1 期望的 `phase1-patch1-<run>`；prepare 不再产出该 artifact。
- arm replay 的工作区始终是“目标仓 master @ base-sha + generation patch”，两种 operation 同一条路径。
- `validate_only` 不传 `--push`，全程不写 GitCode；`scenario_one` 在重放结束后推送中间分支。

## 实施步骤

### 1. 删除 pipeline_smoke

按上一节清单删除工作流分支、Python 子命令/函数、测试和文档。删除后：

- `prepare.if` 只匹配 `validate_only` / `scenario_one`；`operation` 默认值改为 `validate_only`。
- rounds 的 `max_rounds` 固定为 `'3'`；`DEEPSEEK_API_KEY` 传入条件简化为 `secrets.AI_API_KEY || secrets.DEEPSEEK_API_KEY`。
- 原生验证步骤不再有 `inputs.operation != 'pipeline_smoke'` 条件。
- package 只产出 `phase1-candidate-<run>`，删除 `phase1-smoke-candidate` 与 smoke handoff。

### 2. 抽出可复用的容器重放核心

新增 `scripts/lib/container_replay.py`，从 `scripts/harness/upgrade_repair.py` / `upgrade_apply.py` 抽取：

- `build_replay_prompt(...)`：复用 `.github/agents/image-creator.md`（场景一）或 `upgrade-creator.md`（场景二）+ `container_verification_section(mode="generate"|"replay", arch=...)`。
- `run_container_rounds(...)`：staging 复制、容器内逐条重放、`success=false` 判定、findings 回灌、`_reset_workspace`、确定性校验（`version_upgrade.check_dockerfile`、`supporting_files.validate`、`bash -n` 测试脚本）。
- `commit_and_push_branch(...)`：固定 bot 身份、commit、`+refs/heads/<branch>:refs/heads/<branch>` 推送。

`upgrade_repair.py` / `upgrade_apply.py` 改为调用这些函数，保留现有公开名字与行为，确保 `tests/test_upgrade_repair.py` / `test_upgrade_workflow.py` 不变。

### 3. 新增 flow 子命令 `phase1-replay`

实现放 `scripts/harness/phase1_replay.py`，由 `flow.py` 统一暴露。

参数：

```
phase1-replay
  --workspace <repo> --task-spec <json> --architecture x86_64|aarch64
  --mode generate|replay --base-sha <sha>
  --patch-out <changes.patch> --report-dir <dir> --opencode <path>
  [--branch <name>] [--push] [--instructions ""]
```

两种调用的差异只在 `--mode` 与 `--architecture`：

- `x86_64 / generate`（prepare 内）：prompt 要求“把 Dockerfile 在真实容器里逐条跑通、失败当场修”，允许修构建问题。
- `aarch64 / replay`（replay-aarch64 内）：prompt 要求“同一份 Dockerfile 在 arm64 上重放，只修架构相关问题，不改 x86 已验证通过的步骤”。

流程：

1. 读取 TaskSpec（schema v1）与 base SHA；确认 `--architecture` 与 runner 架构一致。
2. `git checkout -b <branch>`（默认 `TaskSpec.branch + "-" + GITHUB_RUN_ID`），把 incoming 变更提交为本地基线，避免 `_reset_workspace` 清掉已有产物。
3. 定位 `{domain}/{app}/{version}/{os}/Dockerfile` 与 `{domain}/{app}/tests/test.sh`，复制版本目录为 staging。
4. 用 `image_creator` role 在容器里重放，最多 2 轮；只接受 `dockerfile` 与 `test_script` 两个输出。
5. 确定性校验通过后写回工作区；`git diff --binary --full-index <base-sha>` 产出 `--patch-out`（累计 patch）。
6. 若有文件改动：commit；仅当 `--push` 时推送到 `GITCODE_FORK_REPO`（为空时回落到 `<GITCODE_BOT_USERNAME>/openeuler-docker-images`）。
7. 写 `replay-report.json`（arch、mode、changed files、findings、status、branch、pushed）。
8. 失败（Agent 判定不可构建 / 校验耗尽）非零退出，不产出 patch。

### 4. 修改 create_new_images.yml

- `prepare`
  - 在 `Generate candidate via agent` 之后、`Create generation patch` 之前，新增 `Replay Dockerfile in x86_64 container`：
    - 调用 `flow.py phase1-replay --architecture x86_64 --mode generate`
    - 不带 `--push`，prepare 仍不含 `GITCODE_TOKEN`
  - 删除 `Stage round 1 candidate` / `Upload round 1 candidate`（patch1 改由 replay-aarch64 产出）。
  - 继续上传 `phase1-generation-<run>`。

- 新增 `replay-aarch64`（名称：`Replay aarch64`）
  - `runs-on: [self-hosted, Linux, ARM64, oe-upgrade-arm64]`，`timeout-minutes: 360`
  - `needs: [prepare]`
  - `if: always() && prepare.success && (operation == 'validate_only' || operation == 'scenario_one')`
  - 步骤：
    1. checkout → `phase1-setup(aarch64, preflight)` → 安装依赖
    2. 下载 `phase1-generation-<run>`
    3. `phase1-replay` action：clone master @ base-sha + apply `changes.patch`
    4. `flow.py phase1-replay --architecture aarch64 --mode replay`；`--push` 与 token 仅在 `operation == 'scenario_one'` 时启用
    5. 组装 `phase1-patch1/` → 上传 `phase1-patch1-<run>`
    6. 上传 `phase1-arm-replay-<run>` 诊断证据
    7. `always()` 清理本 run 容器/镜像

- `round-1`
  - `needs` 增加 `replay-aarch64`
  - `if` 改为：`replay-aarch64` 成功，或（`replay-aarch64` skipped 且原有 prepare/seed-resume 条件成立）
  - round-2..4 不变。

- `finalize-trigger-issue`
  - `needs` 增加 `replay-aarch64`
  - `FAILURE_SUMMARY` 增加其结果；`replay-aarch64` 失败时下载 `phase1-arm-replay-<run>` 到 `needs-human`。

- 中间分支：scenario_one 重放成功后推送，失败运行保留供排查；本轮不做自动删除。

### 5. validate_only 的“无 GitCode 写”路径

- prepare 的 x86 重放与 replay-aarch64 都不推分支：x86 重放没有 `--push`，arm 重放在 validate_only 下也没有 `--push`。
- arm 工作区始终从公开 master + base-sha + generation patch 重建。
- 现有测试不变：prepare / seed-resume / package-candidate / round 组件仍无 `GITCODE_TOKEN`。

### 6. 产物 / resume 兼容

- `phase1-generation-<run>`：契约不变，但 `changes.patch` 包含 x86 容器重放的修复。
- `phase1-patch1-<run>`：新运行由 `replay-aarch64` 产出。
- `phase1-patch2..4`、`phase1-converged`、`phase1-decide*`、`phase1-needs-human`：不变。
- `resume`：prepare / replay-aarch64 全部 skipped，沿用 seed-resume 的 patch 续跑。
- `fork_pr`：只读 candidate，不受影响。

### 7. 测试与文档

更新 `tests/test_new_image_workflow.py`：

- 删除所有 `pipeline_smoke` 断言（operation 选项/默认值、smoke 步骤、smoke candidate）。
- `test_scenario_one_rejects_an_existing_application_before_agent`（新增 x86 重放步骤顺序）
- `test_every_round_validates_one_candidate_on_both_architectures`（round-1 needs / if，max_rounds 固定）
- `test_artifact_producers_cover_each_package_input_mode`（patch1 改由 replay-aarch64 产出）
- `test_round_artifact_producers_and_consumers_use_the_same_templates`
- `test_jobs_and_run_have_readable_display_names`（新增 `replay-aarch64`）
- `test_native_jobs_use_exact_self_hosted_labels_and_no_emulation_actions`（arm 新 job 标签）
- `test_replay_action_always_pins_the_exact_validated_base_sha`（`phase1-replay` 使用次数 4 → 5）
- 新增：
  - `test_prepare_replays_dockerfile_in_x86_container_before_emitting_patch`
  - `test_validate_only_replay_job_never_pushes`
  - `test_arm_replay_produces_patch1`
  - `test_replay_jobs_do_not_build_the_image_natively`

其他测试：

- `tests/test_phase1_cli.py`：删除 smoke 子命令断言。
- `tests/test_generation_pipeline.py`：删除 `write_smoke_candidate` / `_require_phase1_task` 断言。
- `tests/test_native_validation.py`：删除 `validate_native_smoke` 断言。
- `tests/test_shared_harness_facades.py`：删除 `write_smoke_candidate` 断言。
- 删除 `tests/test_smoke_candidate.py`。

新增 `tests/test_new_image_replay.py`（mock `run_agent`）：

- generate / replay 两种 prompt 的差异
- `success=false` 非零退出
- findings 回灌
- 累计 patch 基于 base-sha
- 只有 `--push` 才推送分支
- 只接受 Dockerfile + test_script 两类文件

文档：`README.md` §3.1 / §3.2 / §3.3、AI Key 说明、部署验证步骤、runner 标签说明；`DESIGN.md` §3.2；`docs/repository-overview.md`。

## 验证方式

1. 单测：
   - `python -m pytest tests/test_new_image_workflow.py tests/test_new_image_replay.py tests/test_upgrade_workflow.py tests/test_upgrade_repair.py tests/test_generation_pipeline.py tests/test_phase1_cli.py tests/test_native_validation.py -q`
   - 全量 `python -m pytest -q`
2. 工作流语法：`actionlint`（若本地可用）。
3. 线上空跑：
   - `operation=validate_only`：确认 prepare 里先做 x86 容器逐条重放、再 emit patch；arm replay 不推分支；round-1 双架构通过；不交付。
   - `operation=scenario_one`：确认 x86 容器重放、arm AI 重放、中间分支推送、round-1 使用最终 patch、PR 正常创建。
4. 故障注入：让 x86 或 arm 重放返回 `success=false`，确认不产生下一阶段产物、Issue 回写 needs-human-review 并附对应证据。

## 风险与回滚

- **删除 pipeline_smoke**：部署自检需要改用 `validate_only`（会调用 AI）。需同步更新 README 的部署验证步骤。
- **prepare 时长增加**：x86 容器逐条重放会增加 prepare 时间，沿用 720 分钟预算。
- **arm 重放成本**：独立 360 分钟预算，失败即停，不进入 round。
- **中间分支**：分支名追加 run_id，避免并发/旧分支覆盖；失败保留供排查。
- **不变量**：validate_only 无 GitCode 写；只有 decide 与两次容器重放拿模型 key，需同步更新 `test_only_the_decision_stage_receives_a_model_key` 的断言范围。
- **回滚**：工作流改动可单独回退；新增脚本与共享模块保留不使用即可；无 TaskSpec schema 变更，旧 artifact 仍可 resume。
