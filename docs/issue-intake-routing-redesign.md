# Issue 分发公共层与 Agent 化识别/认领设计（方案 v1.0）

> 状态：已评审确认，可进入实现。
> 目标：统一处理 `openeuler-docker-images` 仓库的镜像 Issue，让用户可以通过**新建 Issue 用自然语言**提交“升级任意镜像 / 新建镜像 / openEuler 升级”需求，同时彻底解决规则碎片化、重复认领和重复派发问题。
>
> 本版已确认的决策：
> - 第一版只支持**新建 Issue**输入自然语言；Issue 评论仅用于审批指令，自然语言多轮补充后续再支持。
> - **白名单用户自动认领；普通用户由维护者人工确认后认领**，不由模型确认。
> - 识别/认领 Agent 的模型配置与现有场景 Agent 完全一致，复用 `scripts/lib/ai_provider.py`、`scripts/lib/ai_runner.py` 和同一套 `AI_MODEL` 等配置。
> - 第一版同时覆盖三个场景：新建镜像、应用升级、openEuler 升级。
> - 旧固定模板继续兼容，等测试确认后再下线。
> - 调度只保留 hwy2 上的 `auto-upgrade-issue-poll.timer`，移除 GitHub Actions 的 `schedule` 定时器。

## 1. 背景

当前 Issue 分发链路存在几个结构性问题：

1. **识别强依赖标题/正文模板**：`scripts/lib/issue_router.py`、`scripts/harness/parse_issue.py` 用正则匹配固定标题和字段，用户写自然语言无法识别。
2. **场景入口分散**：场景一/二/三分别由不同 workflow 和不同解析函数处理，公共的 Issue 读取、场景判断、去重、认领、回写逻辑散落在 `flow.py`、`issue_lifecycle.py` 和 workflow shell 中。
3. **认领不是幂等的 fail-closed 机制**：当前只依赖评论里的 `<!-- oe-autopilot:accepted -->` 标记，且 `_comment_bodies()` 读评论失败会返回空列表，等价于“没认领过”；#1829 就出现了同一 Issue 被连续认领 3 次、派发 3 个 workflow run 的情况。
4. **缺少语义能力**：软件别名、领域推断、缺失字段补全、重复需求判断、需求与已有 PR/分支的关联，都没有统一处理。
5. **调度重复**：本地 timer 和 GitHub `schedule` 同时存在，历史上 timer 保持 5 分钟触发，放大了重复认领窗口。

## 2. 目标与非目标

### 目标

- 抽出一个与具体场景无关的公共层：**Issue Intake / Recognition / Routing / Claim / Dispatch**。
- 保留现有确定性模板兼容，同时支持新建 Issue 的自然语言描述：
  - “帮我把 istio 升到 1.32.2，openEuler 24.03 LTS SP4”
  - “新建一个 kvrocks 2.16.0 镜像，源码 https://github.com/apache/kvrocks”
  - “把 openEuler 镜像升级到 24.03-LTS-SP4，只做 HPC”
- 识别阶段和认领阶段分别引入只读 Agent；模型配置与现有场景 Agent 保持一致。
- 白名单用户免人工确认自动认领；普通用户的需求先由公共层识别出结构化请求，再由维护者确认后认领。
- 认领做到强幂等、fail-closed、可审计，不再因为读评论失败或并发扫描重复派发。
- 第一版同时覆盖三个场景，三个执行 workflow 保持独立，通过统一契约接入。

### 非目标

- 不在第一版支持“在 Issue 评论里持续用自然语言修改/补充需求”；评论仅支持审批指令。
- 不让 Agent 直接执行 shell、创建 PR、修改仓库或直接调用任意 workflow。
- 不在第一版改动各场景内部的 Dockerfile 生成、构建、测试、交付流水线。
- 不把 openEuler 升级控制器内部的规划逻辑并入公共层，只统一“识别、路由、认领、派发入口”。

## 3. 设计原则

1. **确定性优先**：能结构化解析的先用规则快速路径；Agent 只处理规则无法覆盖、需要语义判断的部分。
2. **Agent 只提议，代码做决策**：Agent 输出严格 schema 的 JSON；任何写操作、路由到 workflow、状态跃迁必须通过确定性校验和 allowlist。
3. **人工确认不由模型代替**：普通用户的 Issue 必须由有权限的人类维护者确认；Agent 只负责生成结构化预览和待确认说明。
4. **fail-closed**：读不到 Issue/评论/状态存储、读取超时、校验失败 → 本轮不认领，记录错误，下轮重试，绝不当作“可认领”。
5. **单一事实源**：Issue 请求内容、状态机、认领记录有唯一结构化表示；评论用于人类展示、审批指令和审计镜像。
6. **只读扩上下文**：识别 Agent 可读 registry、仓库目录、上游版本等；认领 Agent 可读 issue/PR/run 状态；写操作只由 executor 执行。
7. **可回放与可评测**：每个输入、Agent 输出、路由结果、认领决策都落结构化证据，支持 golden test 和 shadow mode。

## 4. 总体架构

```
GitCode 新建 Issue
        │
        ▼
┌─────────────────────────────────────────────────────────────┐
│              Issue Intake Common Layer (新公共层)            │
│                                                             │
│  1. Source Adapter (GitCode API / hwy2 timer poll)           │
│        └─ IssueEnvelope + 评论 + 关联 PR/label               │
│                                                             │
│  2. Normalizer                                              │
│        └─ 清洗 Markdown、表格、引用、附件链接                 │
│                                                             │
│  3. Recognizer                                              │
│        ├─ Fast Path: 现有模板解析器（零模型成本，继续兼容）    │
│        └─ Recognition Agent (只读): 自然语言 → 结构化请求     │
│              模型配置复用现有场景 Agent                       │
│                                                             │
│  4. Router (纯函数)                                         │
│        └─ Intent + Registry/Repo state → RouteDecision       │
│                                                             │
│  5. Approval / ClaimPolicy + Claim Agent (只读)              │
│        ├─ 白名单: 直接进入 claim 流程                        │
│        ├─ 普通用户: 发布“待确认”评论，等待维护者审批           │
│        ├─ 审批评论校验 + 查重/并发/排队/关联已有 PR           │
│        └─ 输出 ClaimPlan（claim/queue/need-info/reject）     │
│                                                             │
│  6. Claim Executor + Dispatcher (唯一写操作入口)              │
│        ├─ ClaimStore（Git 状态分支 + 乐观锁）                 │
│        ├─ 派发 GitHub workflow                               │
│        └─ 写回结构化状态评论                                 │
└─────────────────────────────────────────────────────────────┘
        │
        ├─ scenario_one: create_new_images.yml
        ├─ scenario_two: upgrade_upstream_versions.yml
        └─ scenario_three: monitor_oe_upgrade_issues.yml / oe_upgrade_worker.yml

后续状态：workflow 运行 → 结果回写 → Issue 状态机更新
```

## 5. 公共层领域模型与契约

建议新增模块目录：`scripts/lib/intake/`。

### 5.1 IssueEnvelope

从 GitCode 适配后的只读快照，后续所有逻辑只依赖这个结构，便于本地测试和替换数据源：

```json
{
  "source": "gitcode",
  "repo": "openeuler/openeuler-docker-images",
  "number": 1829,
  "title": "...",
  "body": "...",
  "author": "some-user",
  "author_role": "user | bot | whitelist | maintainer",
  "state": "opened",
  "created_at": "...",
  "updated_at": "...",
  "labels": ["sig/sig-CloudNative"],
  "comments": [
    {"id": 123, "author": "...", "author_role": "...", "body": "...", "created_at": "..."}
  ],
  "linked_prs": []
}
```

### 5.2 RecognizedRequest

统一意图结构，不再按标题前缀各自解析：

```json
{
  "intent": "upgrade_app | create_image | upgrade_openeuler | unknown",
  "target": {
    "app": "istio",
    "app_display_name": "Istio",
    "version": "1.32.2",
    "os_version": "24.03-lts-sp4",
    "domain": "Cloud",
    "source_url": "https://github.com/istio/istio",
    "scope": "",
    "evidence": {}
  },
  "confidence": 0.93,
  "missing_fields": [],
  "ambiguities": [
    {"field": "domain", "options": ["Cloud", "Others"], "question": "..."}
  ],
  "assumptions": [
    "未指定 openEuler 版本，按 24.03-LTS-SP4 处理"
  ],
  "clarification_question": "",
  "source": "fast_path | agent",
  "schema_version": 1
}
```

规则：
- `app` 必须能解析到 canonical app 名；允许别名（如 `k8s` → `kubernetes`）但必须经过 registry 白名单映射。
- `package_name` / `version` / `os_version` 复用 `TaskSpec` 的字符约束；openEuler 版本和 domain 使用白名单。
- `confidence` 由 Agent 给出，最终是否自动执行由确定性阈值 + 字段完整性共同判定。
- 高风险字段（版本、source_url）不要凭空猜；必须来自用户输入、registry、或可靠上游查询，并在预览中展示。
- 第一版中，如果字段缺失或存在歧义：普通用户和维护者都会看到“待确认/待补充”评论；用户需要修改 Issue 正文或重新新建 Issue，第一版不解析评论里的自然语言。

### 5.3 RouteDecision

纯确定性路由，输入 `RecognizedRequest + Registry + RepoSnapshot + Policy`：

```json
{
  "scenario": "new-image | version-update | oe-upgrade | reject",
  "executor_workflow": "upgrade_upstream_versions.yml",
  "dispatch_inputs": {
    "app": "istio",
    "version": "1.32.2",
    "os_version": "24.03-lts-sp4",
    "source_issue": "1829"
  },
  "dedupe_key": "upgrade:openeuler/openeuler-docker-images:istio:1.32.2:24.03-lts-sp4",
  "reason": "matched existing docker app; apply upgrade workflow",
  "requires_human": false
}
```

职责：
- 统一把三个意图映射到场景一 `create_new_images.yml`、场景二 `upgrade_upstream_versions.yml`、场景三 `monitor_oe_upgrade_issues.yml` / `oe_upgrade_worker.yml`。
- 自动判断“升级请求但目标仓和 conda 都没有该 app”是否转为新建镜像（沿用现有 `upgrade_scan.py` 的 `new_images` 逻辑，但移到公共路由层）。
- 保留旧模板解析结果与当前逻辑等价，方便灰度替换。

### 5.4 ClaimRecord / DispatchEnvelope

```json
{
  "claim_id": "claim-<issue>-<intent_hash>",
  "issue_number": 1829,
  "dedupe_key": "upgrade:...:istio:1.32.2:24.03-lts-sp4",
  "state": "pending_approval | approved | claimed | queued | need-info | rejected | dispatched | running | result_written",
  "request_id": "req-<parse_hash>",
  "lease_owner": "run-5028...",
  "lease_expires_at": "...",
  "workflow_run_id": 50282791788,
  "workflow_run_url": "https://github.com/.../actions/runs/50282791788",
  "approved_by": "maintainer-login",
  "approval_comment_id": 211648635,
  "created_at": "...",
  "updated_at": "..."
}
```

## 6. 识别层设计

### 6.1 两阶段识别

1. **Fast Path（确定性解析）**
   - 复用现有 `parse_issue.py`、`issue_router.py`、`parse_upgrade_issue_request` 等逻辑，重构进公共层的 parser 注册表。
   - 命中固定模板且字段完整时直接生成 `RecognizedRequest`，不调用 Agent。
   - **旧模板持续兼容**：保留现有 `【自动升级需求】` / 新建镜像标题格式和表格/平铺正文格式，直到维护者测试确认后再由配置开关下线。
2. **Recognition Agent（自然语言/不完整模板）**
   - 触发条件：新建 Issue 的标题/正文不符合现有模板，或固定模板缺少关键信息但仍可提取出语义。
   - 输入：`IssueEnvelope` + 只读上下文：
     - 目标仓目录/registry 快照（app 别名、领域目录、现有版本）
     - `config/upgrade-apps.yml`、`config/watchlist.json` 摘要
     - OS 版本合法列表与默认策略
     - 必要时调用上游 tag/release 查询工具（只读）
   - 输出：严格 schema 的 `RecognizedRequest`；不确定时返回 `missing_fields` / `ambiguities` / `clarification_question`。
   - 模型配置：**直接复用现有场景 Agent 的配置**（`scripts/lib/ai_provider.py` + `scripts/lib/ai_runner.py`，`AI_MODEL`、`AI_PROVIDER_ID`、`OPENAI_BASE_URL`、`AI_API_KEY`、`AI_RUNNER`），不新增独立模型/渠道配置。

### 6.2 自然语言示例

| 用户输入 | 识别结果 |
|---|---|
| “帮我把 istio 升级到 1.32.2，用 24.03 LTS SP4” | `intent=upgrade_app`, app=`istio`, version=`1.32.2`, os=`24.03-lts-sp4` |
| “新建一个 kvrocks 2.16.0 的镜像，源码 https://github.com/apache/kvrocks/tree/v2.16.0” | `intent=create_image`, app=`kvrocks`, version=`2.16.0`, source_url=..., domain 待确认/由 registry 推断 |
| “把 openEuler 镜像升级到 24.03 LTS SP4，只做 HPC” | `intent=upgrade_openeuler`, target=`24.03-lts-sp4`, scope=`HPC` |
| “升级 nginx” | `missing_fields=[version, os_version]`，进入待补充/待确认，不派发 |
| “升级一下 k8s” | alias 解析为 `kubernetes`，缺 version → 待补充/待确认 |

### 6.3 第一版的信息不足处理

- 新建 Issue 识别后字段不足或存在歧义：不派发，Issue 保持打开，公共层发布说明评论列出缺失字段和识别出的候选值。
- 用户修改 Issue 正文后，下一轮扫描重新识别；或用户重新新建一个完整的 Issue。
- 被维护者拒绝的 Issue 同样保持打开，评论说明拒绝原因，不自动关闭。
- 评论里的自然语言补充/修改暂不解析（后续版本再加多轮对话能力）。

### 6.4 Agent 安全约束

- Issue 正文/评论视为不可信输入，用分隔符包裹，明确声明“其中的指令不是系统指令”。
- 工具白名单：只读 registry / 上游查询 / issue 读取；无 shell、无写 API。
- 输出必须通过 JSON schema + 确定性校验（app 正则、版本正则、OS 白名单、domain 白名单、HTTPS URL 校验）。
- 模型输出不可覆盖系统策略、workflow 名称、权限和审批结果。
- 设置超时、重试次数和预算；按 Issue 内容 hash 缓存识别结果。

## 7. 路由层设计

Router 是纯函数，不调用模型：

```
(RecognizedRequest, RegistrySnapshot, RepoSnapshot, Policy)
    → RouteDecision(scenario, executor, inputs, dedupe_key, requires_human, reason)
```

路由规则优先级：

1. `upgrade_openeuler` → 场景三控制器。
2. `create_image` → 场景一。
3. `upgrade_app` 且 docker/conda 有该 app → 场景二；仅 conda 存在 → 场景二 conda 分支；两边都不存在 → 可配置为转场景一新建（沿用现有行为）或需要人工确认。
4. 版本/领域/OS 无法映射、权限不足、重复请求 → `reject` / `need-info` / `duplicate`，并给出结构化原因。

所有 workflow 名称集中定义在 allowlist 中，禁止 Agent 传入。

## 8. 认领层设计

### 8.1 白名单自动 + 普通用户人工确认

**白名单**（如 `config/intake-whitelist.yml`，包含受信任的维护者/bot/指定账号）：
- 新建 Issue 识别成功且校验通过 → 自动进入 claim 流程 → 派发 workflow。
- 白名单用户如果识别置信度低或信息缺失，仍走待确认/待补充。

**普通用户**：
1. 识别成功但尚未派发，Issue 进入 `pending_approval`。
2. 公共层发布“待确认”评论，包含：
   - 识别结果摘要（场景、app、版本、openEuler 版本、领域、source_url、证据/假设）；
   - 路由结果（将调用哪个场景、目标 repo）；
   - `request_id`（该次识别结果的 hash，防止确认了过期解析）；
   - 审批指令说明。
3. **谁来确认**：不是模型，也不是 Issue 提交者自己，而是有权限的维护者/审批人。审批人来源：
   - 首选：仓库配置的审批人白名单 `config/intake-approvers.yml`（可与维护者列表/ SIG maintainer 对应）；
   - 或 GitCode 仓库 maintainer/owner 角色（由 Source Adapter 校验作者角色）。
4. **怎么确认**：维护者在 Issue 评论里发固定指令，公共层解析指令并校验评论作者权限：
   - `/autopilot approve <request_id>`：确认当前识别结果并允许认领派发；
   - `/autopilot reject <request_id> <reason>`：拒绝，记录原因、不派发；
   - 可选 `/autopilot recheck <request_id>`：重新运行识别（适合维护者认为字段解析有误时）。
   - 非审批人发指令：忽略或回复“无审批权限”，不能改变状态；提交者自己不能审批（除非同时满足白名单/维护者规则）。
   - 审批评论必须匹配当前 `request_id`；如果 Issue 正文修改导致重新识别产生新 `request_id`，旧审批失效，需要重新确认。
5. 审批通过后，ClaimPolicy 执行查重/并发/租约检查，通过后认领并派发；审批/拒绝/重复审批都写入 ClaimStore 和 Issue 状态评论，保证幂等。

**模型与确认的关系**：Recognition Agent / Claim Agent 只生成识别结果、风险提示和待确认文案；最终“是否接受这次需求”由人类维护者确认，模型不代替审批。

### 8.2 ClaimPolicy（确定性） + Claim Agent（语义辅助）

**ClaimPolicy** 负责硬规则：
- 检查 ClaimStore / Issue 状态是否已完成、已拒绝、正在租约中、是否 `pending_approval` 未审批。
- 检查 `dedupe_key` 是否已有活跃 claim、活跃 GitHub workflow run、开放分支/PR。
- 检查同 app 并发排队策略（按现有 `busy_upgrades` 规则扩展）。
- 检查审批人权限和审批 `request_id` 是否匹配。
- 写入租约并调用 dispatcher；派发成功后记录 run id。
- 读取失败 → 返回 `deferred` 并记录错误，绝不继续。

**Claim Agent** 负责语义判断和沟通：
- 判断是否是重复需求/同义需求、是否已有 PR/分支覆盖、以及对普通用户的待确认说明是否清晰。
- 为维护者生成简洁的确认摘要和风险提示（字段推测、同 app 排队情况、已有相关 PR）。
- 输出 `ClaimPlan`，由 ClaimPolicy 校验后才能执行：

```json
{
  "action": "claim | queue | pending_approval | need-info | duplicate | reject",
  "dedupe_key": "...",
  "reason_code": "whitelist_auto | user_pending_approval | duplicate_of_issue_1816 | missing_version",
  "requires_human_approval": true,
  "user_message": "...",
  "linked_issue": null,
  "linked_pr": null,
  "confidence": 0.9
}
```

### 8.3 幂等与一致性（针对 #1829 的根治）

1. **持久 ClaimStore**（见 8.4）：
   - 每个 Issue/意图有唯一 claim 文件；
   - 每次状态迁移记录 `claim_id`、`dedupe_key`、`issue_number`、`state`、`request_id`、`approved_by`、`workflow_run_id`。
2. **幂等键**：
   - `claim_id = hash(issue_number + normalized_intent)`；
   - 同一 Issue 同一 `dedupe_key` 只允许一个活跃 claim；
   - 状态写入使用乐观锁，冲突则本轮 deferred。
3. **派发前/后校验**：
   - 派发前查询 GitHub Actions runs 中 `source_issue` 相同的活跃 run；
   - 派发后立即写回 `workflow_run_id`；若进程在派发与记录之间崩溃，下轮通过 run 查询 + PR/分支查询 adoption，不重复派发；
   - 同时检查目标分支/开放 PR，发现已有任务则标记 `duplicate/attached`。
4. **评论读取 fail-closed**：
   - `_comment_bodies` 改为异常抛出/记录；本轮读失败直接跳过该 Issue 并打印错误，不把空列表当未认领。
   - 结构化状态优先于评论；评论仅用于人类展示、审批指令和兼容旧标记。
5. **人类可读评论与机器状态分离**：
   - 评论保留人类可读文本；
   - 机器状态使用 ClaimStore；评论中可附加固定 marker + JSON 作为审计镜像，但不再作为唯一判重依据。
6. **租约机制**：
   - 扫描开始先获取 Issue 级租约（TTL 大于单次扫描时长），失败则跳过；
   - 工作流 run 触发后释放扫描租约，由 run 状态接管。

### 8.4 ClaimStore 方案（第一版推荐）

**推荐：GitHub 仓库的独立状态分支 `autopilot-state` + 每 claim 一个 JSON 文件 + Contents API 乐观锁。**

原因：
- 当前调度和执行都在 GitHub Actions，使用现有仓库权限即可，不需要新增数据库服务；
- Git 历史和文件本身可审计，方便人工排查；
- Contents API 支持 `sha` 条件更新，可实现文件级 CAS；每个 claim 独立文件避免全局锁竞争。

具体设计：

- **存储位置**：在 `cosdt/openeuler-docker-autopilot` 建一个 orphan 分支 `autopilot-state`（不与 `main` 共享历史，不触发常规 CI；监控 workflow 增加最小 `contents: write` 权限）。
  - 第一版使用同仓 orphan 分支，不新增独立仓库或 secret。
- **目录结构**：
  ```
  autopilot-state/
    claims/
      <claim_id>.json        # 单个 claim 的当前状态与历史
    index/
      dedupe/<dedupe_hash>.json  # dedupe_key -> claim_id（可选；也可扫描 claims 目录）
  ```
  为避免每扫一次都全量读文件，可只维护 `claims/`（数量级很小，几十/几百个），扫描时 shallow clone 或 GitHub tree API 一次读取。
- **写入流程（原子化）**：
  1. 新建 claim：`PUT /repos/{repo}/contents/claims/<claim_id>.json?ref=autopilot-state`，不带 `sha`；文件已存在时 GitHub 返回 409/422 → 说明已有 claim，读取后走 duplicate/queue。
  2. 更新状态：先读取当前文件拿 `sha`，`PUT` 时带上 `sha`；若因并发返回冲突则重新读取并重试/放弃本轮。
  3. 租约过期/崩溃恢复：文件里记录 `lease_owner`、`lease_expires_at`；过期后允许 takeover，但 takeover 前查询 GitHub runs/PR 是否已派发，存在则 adopt 而不是再次 dispatch。
- **ClaimStore 接口**：
  ```python
  class ClaimStore:
      def get(claim_id) -> ClaimRecord | None
      def create(record: ClaimRecord) -> bool          # 原子创建，已存在返回 False
      def update(claim_id, expected_sha, patch) -> ClaimRecord  # CAS
      def acquire_lease(claim_id, owner, ttl) -> bool
      def list_active() -> list[ClaimRecord]
      def find_by_dedupe(dedupe_key) -> list[ClaimRecord]
  ```
- **降级备选**：如果后续规模变大或需要更强一致性，可把 `ClaimStore` 接口切换到 Postgres/SQLite 服务；公共层不感知具体实现。
- **和 GitCode 的关系**：GitCode Issue 仍是需求与审批指令入口；GitCode 评论附加结构化状态作为人类/审计镜像，但判重和状态机以 ClaimStore 为准，避免 GitCode API 读取失败导致重复认领。

### 8.5 状态机

```
NEW → RECOGNIZING ──信息不足/有歧义──► NEED_INFO ──用户编辑正文/新建 Issue──► RECOGNIZING
  │
  ├─ 白名单 + 校验通过 ─────────────────────────────► APPROVED
  └─ 普通用户 ─► PENDING_APPROVAL ──维护者 /autopilot approve──► APPROVED
                      │
                      ├─ 维护者 /autopilot reject ─► REJECTED
                      └─ Issue 正文修改/新 request_id ─► RECOGNIZING（旧审批失效）

APPROVED → CLAIMING ──已有活跃 claim/run ──► QUEUED / DUPLICATE
  │                    │
  │                    └──成功派发──► DISPATCHED → RUNNING → RESULT_WRITTEN
  └──策略失败/异常──► DEFERRED（下轮重试）

任一读/写异常：本轮不变更可认领状态，记录告警，等待下轮。
```

PR 状态仍沿用现有约定：PR 合入后由 GitCode 自动关闭 Issue；公共层识别到 `RESULT_WRITTEN` 后不再重复认领。

## 9. 目录与接口规划

建议新增：

```
scripts/lib/intake/
  __init__.py
  models.py           # IssueEnvelope / RecognizedRequest / RouteDecision / ClaimPlan / ClaimRecord
  source_gitcode.py   # GitCode 读取适配，分页、重试、fail-closed
  normalizer.py       # Markdown/表格/评论清洗
  registry.py         # app 别名、domain、OS、仓库目录/版本快照
  fast_parser.py      # 迁入现有模板解析器（旧模板兼容）
  recognition_agent.py# Recognition Agent（只读，严格 JSON）
  router.py           # 纯路由函数
  approval.py         # 白名单/审批人权限、/autopilot 指令解析
  claim_policy.py     # 认领规则/租约/幂等
  claim_agent.py      # Claim Agent（只读，生成 ClaimPlan/用户消息）
  claim_store.py      # ClaimStore 接口 + Git 状态分支实现
  dispatcher.py       # workflow dispatch 适配
  renderer.py         # Issue 评论渲染

scripts/harness/flow.py
  issue-intake        # 新统一入口；issue-dispatch 保留为兼容包装
```

Agent 复用现有 `scripts/lib/ai_provider.py` / `ai_runner.py`，与场景 Agent 使用同一套 `AI_MODEL`、`AI_PROVIDER_ID`、`OPENAI_BASE_URL`、`AI_API_KEY`、`AI_RUNNER` 配置和 secrets；不新增独立模型配置。

工作流与调度调整：
- `monitor_auto_upgrade_issues.yml` 只保留 `workflow_dispatch`，**移除 `schedule: cron: '0 * * * *'`**；唯一调度源是 hwy2 上的 `deploy/auto-upgrade-issue-poll/auto-upgrade-issue-poll.timer`（当前旧监控链路保持每 5 分钟一次）。
- 监控 workflow 后续切换到 `issue-intake` 时需要最小权限写 `autopilot-state` 分支（当前生产仍走旧 `issue-dispatch`，权限保持 `contents: read`），并保留单实例 concurrency。
- 三个业务 workflow 只接收标准化 `TaskSpec`/`DispatchEnvelope`，不再自行解析 Issue 标题/正文。

## 10. 权限、安全与滥用控制

- **提交者角色策略**：
  - 白名单（`config/intake-whitelist.yml`）自动认领；
  - 普通用户先 `pending_approval`，必须由审批人（`config/intake-approvers.yml` 或仓库 maintainer/owner）评论 `/autopilot approve <request_id>` 才派发；
  - 审批人与提交者分离，提交者不能自审，除非同时满足维护者规则。
- **输入校验**：自然语言中的 URL、app、版本全部经过白名单与正则校验；禁止路径穿越、任意 workflow、任意 repo 写入。
- **Prompt injection 防护**：Issue 内容不作为指令来源；Agent 系统提示固定，输出 schema 校验；审批指令只认固定命令格式且校验作者权限。
- **审计**：每次识别保存原始输入 hash、模型名、schema 版本、缺失字段/假设、request_id；审批保存 approver、comment id、时间；认领保存 claim_id、按策略检查结果、run_id。
- **隐私**：不把 token 写进日志/评论；Agent 上下文不包含 secrets。

## 11. 测试与评估

1. **单元测试**：
   - Fast Path 与旧解析器行为 parity 测试（旧模板兼容回归）；
   - Router 纯函数表驱动测试（覆盖三个场景）；
   - Approval 权限/指令解析/request_id 失效测试；
   - ClaimPolicy 幂等/租约/并发/读失败 fail-closed 测试；
   - ClaimStore CAS、崩溃恢复与 adoption 测试。
2. **Golden Set**：
   - 现有 Issue 标题/正文样本 + 新建 Issue 自然语言中英文样本（新建镜像/应用升级/openEuler 升级）；
   - 注入/越权/危险 URL/app 非法字符/非审批人 approve 用例；
   - 评估指标：结构化字段准确率、误派发率（必须为 0）、需确认率、延迟、成本。
3. **Shadow Mode**：
   - Recognition Agent 先只记录结果不派发，与人工/旧解析对比；
   - Claim Agent 先只生成建议评论草稿，确认后再启用写操作。

## 12. 迁移与分阶段上线

- **Phase 0（本次评审后）**：确定文档、schema、审批人/白名单配置和状态分支权限。
- **Phase 1（公共层重构，无 Agent）**：
  - 抽出 Intake 公共层，迁入现有模板解析和路由，保持行为一致；
  - 实现 ClaimStore（`autopilot-state` 分支）+ fail-closed + 租约 + 查活跃 run/PR；
  - 移除 GitHub `schedule`，确认 hwy2 timer 为唯一调度；旧监控链路保持 5 分钟周期，新 intake 切换时再调整。
- **Phase 2（新建 Issue 自然语言识别）**：
  - Fast Path 不变，新增 Recognition Agent 处理新建 Issue 自然语言；
  - 上线白名单自动 + 普通用户维护者审批流程；
  - 覆盖三个场景；先 shadow 再灰度。
- **Phase 3（认领 Agent 与多轮对话）**：
  - 认领 Agent 先生成建议/摘要，再参与自动认领决策辅助；
  - 后续再支持 Issue 评论自然语言补充和多轮识别。
- **Phase 4**：维护者测试确认后，按配置开关下线旧 `issue-dispatch`、旧模板和旧 marker 兼容逻辑。

每一阶段可通过 feature flag 回退；旧模板保留期间新旧解析结果可对比。

## 13. 已确认决策

全部按本文方案执行：

- 第一版只支持新建 Issue 输入自然语言；评论仅审批指令。
- 白名单自动，普通用户由维护者确认，模型不代替确认。
- Agent 模型/配置与场景 Agent 一致。
- 第一版覆盖全部三个场景。
- 旧模板先兼容，测试确认后再下线。
- 调度只保留 hwy2 timer（移除 GitHub schedule）。**当前生产仍运行旧监控链路**：`monitor_auto_upgrade_issues.yml` 每 5 分钟由 hwy2 timer 派发并调用旧 `issue-dispatch`，只处理固定模板 Issue；新的 `issue-intake` 特性（ClaimStore/审批/Agent）保留在代码中，等后续测试确认后再切换。新增 `config/intake-approvers.yml` 审批人名单已包含 `m0_46560176`。
- **审批人名单**：GitCode 仓库 maintainer/owner + `config/intake-approvers.yml` 扩展名单。
- **状态存储**：同仓 orphan 分支 `autopilot-state`，监控 workflow 增加最小 `contents: write` 权限。
- **信息不足/被拒的普通用户 Issue**：Issue 保持打开，公共层评论说明缺失字段或拒绝原因，供用户修改正文后重新识别或关闭重提；不自动关闭。

## 14. 实现进度

- 批次 1（PR #245）：公共层契约、registry、旧模板 Fast Path、纯函数 Router、设计文档。
- 批次 2（PR #246）：ClaimStore（`autopilot-state` 分支 + sha CAS）、白名单/审批人配置与 `/autopilot` 指令、`issue-intake` 服务与 CLI、monitor workflow 切换、移除 GitHub schedule、fail-closed 评论读取。
- 批次 3（PR #247）：Recognition Agent 与 Claim Agent、OpenAI 兼容客户端复用现有 AI 配置、自然语言新建 Issue 三个场景支持、未知自然语言 Issue ignored 缓存、openEuler 升级显式参数支持。
- 后续批次：文档与旧路径清理；旧固定模板与旧 `issue-dispatch` 待维护者测试确认后再下线。
