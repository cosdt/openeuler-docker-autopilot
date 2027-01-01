# openeuler-docker-images-workflow

面向 [openeuler-docker-images](https://gitcode.com/openeuler/openeuler-docker-images) 的**应用容器镜像自动化流水线**：把「新增镜像 / 上游版本更新 / openEuler 版本升级」这三类重复劳动，变成由 GitHub Actions 编排、AI Agent 执行、双架构原生构建与功能测试背书的 Pull Request。

确定性代码承载主流程（解析、门禁、构建、测试、交付），Agent 只负责不确定的部分（Dockerfile 编写、测试语义、故障修复），且全程不持有仓库写权限。

---

## 受众导航

| 你是… | 直接跳到 |
|-------|---------|
| **想提需求的社区用户**（希望某个软件有 openEuler 镜像） | [1. 提交新镜像需求](#1-提交新镜像需求) → [8. 常见问题](#8-常见问题) |
| **仓库维护者**（部署 Runner、配置凭据、看流水线是否正常） | [2. 部署与配置](#2-部署与配置) → [3. 场景一：Issue 驱动新增镜像](#3-场景一issue-驱动新增镜像) → [4. 场景二：应用自动升级](#4-场景二应用自动升级) → [8. 常见问题](#8-常见问题) |
| **开发者**（读懂系统、扩展能力） | [6. 系统设计要点](#6-系统设计要点) → [9. 目录结构](#9-目录结构) → [10. 模块说明](#10-模块说明) |

## 目录

- [概述](#概述)
  - [背景](#背景)
  - [解决方案](#解决方案)
  - [核心能力](#核心能力)
  - [当前状态](#当前状态)
- [1. 提交新镜像需求](#1-提交新镜像需求)
- [2. 部署与配置](#2-部署与配置)
- [3. 场景一：Issue 驱动新增镜像](#3-场景一issue-驱动新增镜像)
- [4. 场景二：应用自动升级](#4-场景二应用自动升级)
- [5. 场景三：openEuler 版本升级](#5-场景三openeuler-版本升级)
- [6. 系统设计要点](#6-系统设计要点)
- [7. 产物规范](#7-产物规范)
- [8. 常见问题](#8-常见问题)
- [9. 目录结构](#9-目录结构)
- [10. 模块说明](#10-模块说明)
- [11. 延伸阅读](#11-延伸阅读)

---

## 概述

### 背景

openEuler 社区维护着一批应用容器镜像。系统覆盖三个场景，对应三类高度重复的变更动作：

1. **社区希望新增一个应用镜像**（场景一）——需要研究上游构建方式，按仓库规范写 Dockerfile、`meta.yml`、README、`doc/image-info.yml`，还要补一套能证明镜像真的可用的功能测试。
2. **应用上游发布了新版本**（场景二）——需要为存量应用补一个新版本镜像目录与测试，还要判断已有最新版本的 Dockerfile 是否可信，量大且需要理解上游构建方式。
3. **openEuler 发布新版本**（场景三）——所有存量应用都要补齐新 openEuler 版本的镜像，批量且机械。

场景一、三两类工作共享同一批固定规范，但也都夹着不确定的部分：上游依赖怎么装、服务怎么起、构建失败怎么修。前者适合代码，后者适合 Agent。场景二处理的是版本升级：目标版本与上游证据由 GitCode `【自动升级需求】upgrade ...` Issue 提供，扫描阶段只负责定位目标仓目录，目录复制与元数据登记是确定性的，但 Dockerfile 必须结合 Issue 证据与固定上游源码重新生成，目标版本目录已存在时还要审计现有镜像，因此 AI 同时承担生成与审计。

### 解决方案

本项目用一套流水线覆盖三个场景。场景一 / 三**共享同一套生成、门禁、双架构验证与交付能力**，差异只在触发输入与调度方式；场景二由 GitCode `【自动升级需求】upgrade ...` Issue 提供版本与上游证据，对落后应用做**AI 依证据生成 Dockerfile + 双架构原生验证 + 一应用一 PR**，对目标版本目录已存在的应用做**AI 审计与修复**：

| 场景 | 触发源 | 执行内容 | 输出 |
|------|--------|----------|------|
| **① 新增应用镜像** | GitCode Issue（`【自动升级需求】add <app> <version> docker image on openEuler <version>`） | 解析需求 → 生成镜像文件与测试 → 门禁 → 双架构构建测试 → 有界修复 | 单个应用的完整镜像目录 PR |
| **② 应用自动升级** | GitCode Issue（`【自动升级需求】upgrade <app> to <version> on openEuler <version>`，正文带上游证据字段）/ 手动触发 | 解析 Issue 证据 → 对比目标仓已有目录 → 缺新版本：补测试 + AI 依证据生成 Dockerfile + 元数据落盘 + 双架构验证；已是最新：AI 审计并修复 Dockerfile 与 doc/image-info.yml | 一应用一 PR |
| **③ openEuler 版本升级** | GitCode Issue（`【自动升级需求】upgrade openEuler to <version>`，正文给 Scope）/ 手动 | 控制器按 Issue 固定请求 → 单领域串行规划 → 一次派发一个任务（准备候选 → 4 轮双架构校验 → 封存 → PR）→ 回写 Issue 汇总 | 一任务一 PR，Issue 持续更新进度 |
| **④ 功能测试脚本补齐** | 手动触发（指定软件名） | 定位该软件最新镜像目录 → AI 按 KunpengTest 规范生成 `tests/test.sh` → 静态校验（失败重试 2 轮） | 一软件一 PR（含 Dockerfile 空行触发目标仓构建 + 功能测试） |

场景一 / 三的共同骨架：

```
                        触发（Issue / webhook / 手动）
                                    │
                                    ▼
                       确定性编排器（flow.py / run.py）
                                    │
                                    ▼
                        Image Creator 生成镜像文件
                                    │
                                    ▼
                    确定性门禁（目录边界 · 规范 · hadolint）
                                    │
                                    ▼
                 Testcase Creator ⇄ Testcase QA 对抗（最多 2 轮）
                                    │
                    ┌───────────────┴───────────────┐
                    ▼                               ▼
             x86_64 原生构建 + 测试          aarch64 原生构建 + 测试
                    └───────────────┬───────────────┘
                                    │
                          ┌─────────┴─────────┐
                     失败 │                   │ 双架构均通过
                          ▼                   ▼
                  Code Fixer 有界修复     不可变候选 + 验证证据
                          │                   │
                          └──► 重新验证        ▼
                          （最多 4 轮）    分支推送 → 目标仓 PR
                                │
                        仍不收敛 → 失败
```

**关键约束：双架构必须在同一个候选上同时通过。** 构建在 x86_64 与 aarch64 的原生 Runner 上分别执行，不使用 QEMU 等跨架构模拟——模拟会掩盖架构差异，使双架构验证失去意义。场景二同样守这条线：升级分支在 x86_64 / aarch64 上各自真实构建并跑功能测试，两个都通过才开 PR。

场景二的骨架（一应用一 PR，详见 [4. 场景二：应用自动升级](#4-场景二应用自动升级)）：

```
monitor_auto_upgrade_issues.yml（唯一的 Issue 入口，扫描 【自动升级需求】 Issue，覆盖三个场景）
         ↓ dispatch（app / version / os_version / evidence / source_issue）
upgrade_upstream_versions.yml（也可手动 app+version）
         ↓
discover：Issue 证据 / 清单（手动 version / source_url）+ 目标仓已有版本 → 升级矩阵（缺字段 / 已有 PR 跳过；目标版本已存在转审计）
         ↓
_升级应用（matrix，一应用一 PR）
  prepare：完整克隆 → AI 依证据生成 Dockerfile → 缺测试则补 tests/test.sh → 确定性落盘 → commit → 推 auto/version-update/... 分支
         ↓
  validate-x86_64 ∥ validate-aarch64：原生构建 + 功能测试（证据 artifact）
         ↓ 两个架构都通过
  open-pr：跨仓 PR（变更说明 + 功能测试状态 + 本次运行链接）
```

PR CI 失败修复保留为**手动组件**：入口 `ci_fix_pipeline.yml` → `_ci_repair.yml`（prepare → 分析 → 3 轮修复 → code-fix），同一 PR 最多 6 个 run，不再有 cron 自动轮询。

### 核心能力

| 能力 | 说明 |
|------|------|
| **Issue 驱动零干预** | 从结构化 `【自动升级需求】add ...` Issue 提取软件包、上游源码、版本、openEuler 版本与所属领域，自动认领并全程回写状态 |
| **镜像内容生成** | 基于固定版本的上游源码与目标仓规范，生成 Dockerfile、`meta.yml`、README、`doc/image-info.yml` 及附属文件 |
| **功能测试生成** | 为应用生成共享测试入口 `tests/test.sh`，断言精确版本与真实功能路径，而非仅检查进程或端口存活 |
| **Agent 对抗审查** | Testcase Creator 生成、Testcase QA 质疑，分歧不 veto，交由本地验证裁决，降低弱测试与错误断言风险 |
| **确定性质量门禁** | 目录边界、文件规范、候选补丁、工具链与测试契约由代码检查，Agent 无法绕过 |
| **双架构原生验证** | x86_64 与 aarch64 各自独立产出构建与测试结论，一个架构通过不代表整体通过 |
| **健康驱动的就绪判定** | 有 `HEALTHCHECK` 时等待 `healthy`，没有时完整观察 120 秒容器行为；`EXPOSE` 端口不参与就绪调度 |
| **有界自动修复** | Fixer 依据结构化失败证据做最小范围修复，超出轮次上限即停止并保留证据 |
| **升级候选发现** | GitCode `【自动升级需求】` Issue 提供目标版本与上游证据，扫描阶段只与目标仓已有目录对比；缺字段 / 已有 open PR 跳过，目标版本目录已存在转审计；手动触发可用清单兜底 |
| **确定性版本升级** | 复制最新版本目录，Dockerfile 由 AI 依据 Issue 证据与上游源码重新生成（禁止机械替换版本号）；README / `doc/image-info.yml` 更新版本、追加 `meta.yml`；生成内容缺目标版本号即失败交人工 |
| **目标版本已存在的审计与修复** | 目标版本目录已在目标仓时不跳过：确定性检查版本/tag/meta/测试脚本/image-info，AI 审计后由修复 Agent 更新 Dockerfile 与 doc/image-info.yml，推分支并先过双架构原生校验，通过后再开 PR |
| **升级证据** | 由触发 Issue 提供证据包（`source=gitcode-issue`，含 L1 证据、`l3_evidence`、`install_candidates`），作为镜像构建与测试生成的参考，不参与门禁；PR 正文不展开证据；手动路径回落最小 `source=manual` 证据 |
| **PR CI 失败修复（手动组件）** | `_ci_repair.yml` 复用原自动修复链路：诊断 → 容器内逐条执行修复 → arm64 复验，同一 PR 最多 6 个 run；入口为手动 / 显式 dispatch，不再自动轮询 |
| **容器内逐条执行式修复** | 不在文本上盲改：在自托管 Runner 的容器里逐条执行 Dockerfile 指令、失败即修，跑通后反推 Dockerfile 并用 `docker build` 验证 |
| **精准日志抓取** | 从 PR 评论表格逐行解析 FAILED 行，只取实际失败架构的构建 job 日志、排除 trigger/编排层；日志与 `ci_failed` 状态矛盾时主动标记「证据不足」而不是猜根因 |
| **CI 失败知识库** | [`failure-patterns/ci-failure-patterns.md`](https://github.com/cosdt/openeuler-docker-images-KonwledgeBase/blob/main/failure-patterns/ci-failure-patterns.md) 按失败模式归档，修复通过 CI 后追加案例，下次诊断参考（独立知识库仓） |
| **生成类场景只增不改** | 场景一 / 三的存量镜像目录只读，`meta.yml` / README 仅允许末尾追加，由 `gate_diff.py` 差分强制；场景二升级新增版本目录，并在 `meta.yml`、README / `doc/image-info.yml` 的版本表里追加新版本行（旧行保留） |
| **可复现工具链** | hadolint / jq / opencode 版本与 SHA256 锁定在 `.github/toolchain.lock.yml`，Python 依赖锁定在 `python-phase1.lock.txt` |
| **失败可追踪** | 无法自动收敛时保留构建、测试与修复证据，标记为 `failure` 并回写失败摘要交维护者判断 |

### 当前状态

| 阶段 | 范围 | 状态 |
|------|------|------|
| 一 | 场景一：新增应用镜像 | **已打通**。完整走通「Issue 认领 → 生成 → 门禁 → 4 轮双架构验证 → 候选封存 → fork 分支 → 跨仓 PR」 |
| 二 | 场景二：应用自动升级 | **已打通**。GitCode Issue 提供版本与上游证据 → 对比目标仓已有目录 → 缺测试则补 → 确定性复制 + Dockerfile 由 AI 依证据生成 + `meta.yml` → 双架构原生验证 → 一应用一 PR（`monitor_auto_upgrade_issues.yml` → `upgrade_upstream_versions.yml`）。原 PR CI 修复链路保留为手动组件 `_ci_repair.yml` |
| 三 | 场景三：openEuler 版本升级 | **已打通**。GitCode `【自动升级需求】upgrade openEuler to <version>` Issue 驱动：独立手动派发器按固定任务列表直接派发 worker，每个软件一个独立 worker 完成 Prepare / 双架构校验 / 封存 / PR，成功或失败都回写 Issue（`dispatch_oe_upgrade_tasks.yml` → `oe_upgrade_worker.yml`） |

> 升级版本与上游证据由 GitCode `【自动升级需求】` Issue 提供，手动触发时可由软件清单兜底；版本发现只读 Issue 与本地清单，不发起外部版本查询。PR CI 失败修复不再自动轮询，改为手动 / 显式调用（见 [4.6](#46-pr-ci-修复组件手动)）。

**写入目标分级：** 阶段一的交付固定为测试模式——推送到配置的 fork 仓库，再向 `openeuler/openeuler-docker-images` 提跨仓 PR。生产直推模式（`direct_branch_pr`）已在 `DeliveryConfig` 中定义但**尚未接入任何 workflow**，需要显式开启；配置缺失或错误时一律解析为测试模式，任何情况下都不回退到生产仓。

---

## 1. 提交新镜像需求

在 [openeuler-docker-images Issues](https://gitcode.com/openeuler/openeuler-docker-images/issues) 提交 Issue 即可，无需接触本仓库。三个场景的标题、正文与完整示例统一整理在 [`docs/issue-guide.md`](docs/issue-guide.md)。

**① 标题统一以 `【自动升级需求】add` 开头：**

```text
【自动升级需求】add <软件包> <应用版本> docker image on openEuler <openEuler版本>
```

例如：

```text
【自动升级需求】add kvrocks 2.16.0 docker image on openEuler 24.03-LTS-SP4
```

**② 正文至少提供三个字段**（完整示例见 [`docs/issue-guide.md`](docs/issue-guide.md) 第 3 节）：

```markdown
**软件包名称（Package Name）：** kvrocks
**源码仓库（Source Repository）：** https://github.com/apache/kvrocks/tree/v2.16.0
**所属领域（Domain）：** 数据库
```

> 源码仓库建议指向**具体 tag 或 release**，而不是默认分支——任务契约会把它固定下来，避免生成过程中上游漂移。
> 应用版本升级用独立的 `【自动升级需求】upgrade <app> to <version> on openEuler <version>` 标题，见 [4.1](#41-触发与候选发现)。

**③ 领域 → 目标目录映射**（中英文均可识别，未命中的值原样使用）：

| 领域关键词 | 目标目录 |
|-----------|---------|
| 人工智能、AI、机器学习、ML | `AI/` |
| 大数据、bigdata | `Bigdata/` |
| 数据库、db、database | `Database/` |
| 云计算、云原生、虚拟化、网络、cloud | `Cloud/` |
| 高性能计算、HPC | `HPC/` |
| 存储、storage | `Storage/` |
| distroless | `Distroless/` |
| 其他、others | `Others/` |

**④ 提交之后会发生什么：**

1. 监控工作流每 5 分钟扫描一次待处理 Issue，认领后立即回写状态；
2. 生成、门禁、双架构验证过程中持续更新 Issue；
3. 验证通过 → 回复生成的 PR 链接；
4. 无法自动收敛 → 附带诊断证据，标记为 `failure` 并回写失败摘要交维护者判断。

---

## 2. 部署与配置

只有需要自行运行这套流水线的维护者才需要本节。

### 2.1 前置条件：self-hosted Runner

所有构建与验证 Job 都跑在自托管 Runner 上，且必须成对提供两种架构：

| Runner 标签 | 用途 |
|------------|------|
| `[self-hosted, Linux, X64, oe-upgrade-x64]` | x86_64 原生构建与测试（场景一 / 三的 round 校验，场景二的 prepare / validate-x86_64） |
| `[self-hosted, Linux, ARM64, oe-upgrade-arm64]` | aarch64 原生构建与测试（场景一 / 三的 round 校验，场景二的 validate-aarch64） |
| `[self-hosted, Linux, X64, oe-image-x86]` | 固定 x64 镜像构建机 Job：场景二的 create-image、CI 修复轻量阶段、E2E 等 |
| `[self-hosted, Linux, ARM64, oe-image-arm64]` | 固定 ARM64 镜像构建机（保留用于需要固定机器的 Job） |
| `[self-hosted, Linux, oe-any]` | 架构无关 Job（场景一/三的 package / 交付 / Issue 回写，场景二/三的 discover / open-pr / audit / summary / finalize / plan-repairs / conda 登记），X64 与 ARM64 都可承接 |
| `[self-hosted, Linux, X64]` | 监控、查询等轻量 Job（场景三） |
| `[self-hosted, Linux, ARM64, oe-issue-poll]` | 三个场景的 Issue 轮询 Job（hwy2 专用轮询机，与镜像构建机隔离） |
| `[self-hosted, Linux, oe-unit-test]` | 单测门禁（hwy2 上的两个专用实例，见 [2.5 单测门禁](#25-单测门禁)） |

Runner 需预装 **Docker 与 buildx**。能力由 Job 启动时的 `scripts/runner_preflight.py` 自检把关——**缺失即失败，不做临时安装**。同一 Runner 上会有并发 Job，镜像 tag 与容器名均携带唯一标识，避免互相覆盖。

> 校验 Job 以及场景三 worker 的 prepare / package / 交付 / 回写默认都使用通用 `oe-upgrade-x64` / `oe-upgrade-arm64` / `oe-any` 标签池（与场景一一致），可由 `SCENARIO_THREE_*_RUNNER_LABELS` 变量或 `oe_upgrade_worker.yml` 的输入覆盖；只有依赖固定镜像构建机的 specialized Job 仍锁 `oe-image-*`。

Issue 轮询的主调度在 hwy2 上，跑在专用 `oe-issue-poll` Runner 上（与镜像构建机隔离，不会被长任务卡住）：

- **唯一入口** `monitor_auto_upgrade_issues.yml` 覆盖 `add` / `upgrade` / `upgrade openEuler` 三类 `【自动升级需求】` 请求，由 `auto-upgrade-issue-poll.timer` 每 5 分钟派发，安装脚本见 [`deploy/auto-upgrade-issue-poll/install.sh`](deploy/auto-upgrade-issue-poll/install.sh)；新的自然语言 `issue-intake`（审批/ClaimStore/Agent）暂未接入自动监控，后续测试确认后再切换；
- **旧标题已下线**：`【new-image】` / `【new-version】` / `【oe-upgrade】` 不再识别，对应的 `monitor_new_image_issues.yml`、`monitor_upgrade_issues.yml` 已删除；`monitor_oe_upgrade_issues.yml` 仅保留为场景三控制器（按 Issue 编号派发，不再自行扫描）。

GitHub 自带 cron 只作低频兜底，因为其 schedule 属于 best-effort，可能长期延迟或丢跑；需要换机器时设置 Variable `ISSUE_POLL_RUNNER_LABELS`。

**Runner 磁盘巡检。** [`runner_disk_guard.yml`](.github/workflows/runner_disk_guard.yml) 给每台主 Runner 各派一个 Job，在本机取 `/`、`/var/lib/docker`、Runner 工作目录三者中最小的剩余空间；低于 70 GiB 时就地清理 BuildKit/buildx 缓存、停止的容器、未使用镜像和 7 天前的 runner 临时文件。同机另一个实例正在构建时（检测到运行中容器），只做安全清理，跳过 buildx/builder 全量清理。主调度由 hwy2 上的 `runner-disk-guard.timer` 每 30 分钟触发（派发脚本复用 `/etc/oe-issue-poll/token`），安装脚本见 [`deploy/runner-disk-guard/install.sh`](deploy/runner-disk-guard/install.sh)；阈值可用 Variable `RUNNER_DISK_MIN_FREE_GIB` 或手动输入覆盖。轮询机那一路跟随 Variable `ISSUE_POLL_RUNNER_LABELS`，与轮询 / 回写 Job 取同一台机器；并发组按机器隔离（`runner-disk-guard-<机器名>`），单台机器离线排队不会拖住其余机器的巡检。

场景二的发现 / 交付 Job 只需要 Python、git 与网络；双架构验证 Job 额外需要 Docker（由 preflight 把关）。AI Agent 统一使用锁定工具链中的 opencode，**Runner 无需安装 Node.js**；只有把 `AI_RUNNER` 切到 `claude-code` / `claude-code-account` 时才需要 Node 与 Claude Code CLI。

**场景二里与架构无关的 Job 可以跨架构调度。** 这些 Job 使用共同标签 `oe-any`（X64 / ARM64 Runner 都带），空闲的 ARM 机器会直接承接 audit / discover 等长任务；只有真正依赖架构的验证 Job 才锁死 `X64` / `ARM64`。`prepare` 例外，固定跑 `oe-upgrade-x64`：它会在容器里重放 Dockerfile，提前在 x86 上暴露问题，不能漂到 ARM 等验证阶段才发现：

| Job 类别 | 默认标签 | 覆盖方式 |
|---------|---------|---------|
| `discover` / `open-pr` / `audit` / `summary` / `finalize-issue` / `plan-repairs`（架构无关） | `["self-hosted","Linux","oe-any"]` | 输入 `runner_labels`，Variable `UPGRADE_NEUTRAL_RUNNER_LABELS` |
| `conda` 登记（架构无关） | `["self-hosted","Linux","oe-any"]` | `conda_ecopkgs_pr.yml` 的输入 `runner_arch=any`（也可强制 `x64` / `arm64`） |
| `create-image`（只调用 `gh workflow run`，依赖 x64 上的 gh） | `["self-hosted","Linux","X64","oe-image-x86"]` | 输入 `runner_labels`，Variable `UPGRADE_RUNNER_LABELS` |
| `validate-x86_64` | `["self-hosted","Linux","X64","oe-upgrade-x64"]` | `_upgrade_app.yml` 的输入 `x64_runner_labels` |
| `validate-aarch64`（**必须 arm64**） | `["self-hosted","Linux","ARM64","oe-upgrade-arm64"]` | `_upgrade_app.yml` 的输入 `arm64_runner_labels` |
| CI 修复组件（`_ci_repair.yml`） | 轻量 `oe-image-x86`；amd64 `oe-fix-amd64`；arm64 `oe-fix-arm64` | 输入 `x64_runner_labels` / `amd64_runner_labels` / `arm64_runner_labels`，Variables `CI_FIX_*_RUNNER_LABELS` |

**arm64 复验使用持久 BuildKit 层缓存。** 复验是对 derived Dockerfile 的从零 `docker build`，重型镜像（例如 bolt：conan 从源码编 34 个依赖，x86_64 上实测单个编译层就要 4427.6s）每次都从头编，很容易撞 `BUILD_DOCKER_TIMEOUT`（默认 7200s）。因此 `verify-arm` 会带 `CI_FIX_BUILD_CACHE_DIR` 走 `buildx --load` + `type=local, mode=max` 把层缓存留在自托管机器上：同一 PR 下一轮 / 下一天复验同一份 derived Dockerfile 时前缀层直接命中，不同 PR 之间同 base、同版本的层也能复用。缓存目录默认在 `<runner.workspace>/ci-fix-buildkit-cache`（checkout 之外，不会被清理）；builder 不存在时会自动创建一个 docker-container builder，创建/启动失败则**自动退回普通 `docker build`**（缓存是加速手段，不能让它在环境不满足时把构建弄失败）。磁盘占用按需清理：`docker buildx prune -f --filter until=168h`，或直接删缓存目录。

> ⚠️ 缓存只覆盖 `docker build` 的层。Dockerfile 内部的 conan / pip 下载与源码编译要复用，需要在 Dockerfile 里用 `RUN --mount=type=cache`（属于源仓库的改动，不在本仓控制范围内）。

**轻量 Job 默认也走自托管 Runner。** CI 修复组件的 `prepare` / 分析 / `code-fix` 与 Monitor 默认跑 `oe-image-x86`：本仓库所在账号的 GitHub 托管 Runner 额度不可用（`ubuntu-latest` 会在 `prepare` 阶段直接失败），自托管是当前唯一可跑通的选择。若账号额度可用，可通过 `CI_FIX_X64_RUNNER_LABELS` 等 Variable 切到 `["ubuntu-latest"]`——托管 Runner 上 `/opt` 不可写，工具链缓存会自动降级到 Job 临时目录（[`phase1-setup`](.github/actions/phase1-setup/action.yml) 已处理），代价是每个 Job 重新下载一次工具链。

⚠️ 标签必须是合法 JSON 数组字符串（写成 `ubuntu-latest` 这种不带方括号的形式就是错的），否则 Job 会在**调度阶段**直接失败——这类错误发生在 `prepare` 能启动之前，GitHub 只会给一句 invalid expression，所以改完建议先手动触发一次验证。

### 2.1.1 知识库仓

应用注意点与失败模式知识库**已从本仓移出**，统一放在独立仓库
[`cosdt/openeuler-docker-images-KonwledgeBase`](https://github.com/cosdt/openeuler-docker-images-KonwledgeBase)：

```
app-notes/<app>.md                      每个应用的升级注意点（构建预算、已知坑）
failure-patterns/ci-failure-patterns.md CI 失败模式知识库（修复通过后追加案例）
failure-patterns/failure-patterns.yml   机器可读的 verified 模式（注入生成/修复提示）
```

每个需要这些文件的 Job 都用现成的 [`clone-retry`](.github/actions/clone-retry/action.yml)
检出到 `knowledge-base`，代码通过 `KB_DIR` 找到它：

| 环境变量 | 作用 |
|----------|------|
| `KB_DIR` | 知识库检出目录（workflow 默认为 `${GITHUB_WORKSPACE}/knowledge-base`） |
| `KB_REPO` | 知识库仓 `owner/repo`；设 `off` 可让 CI 修复组件回退到本仓 |
| `KB_TOKEN` | **写入**知识库用的 token（读不需要：KB 仓是公开的）。用 **classic PAT + `repo` scope**：组织成员可直接生成，无需 owner 审批；fine-grained PAT 要 owner 批准才能选中组织仓库 |
| `KB_DIRECT_PUSH` | 设为 `true` 时 app note **直接推** `main`，不开 PR |

知识库仓是**公开仓库**，所以读取走匿名 URL，不需要任何凭据：

```yaml
url: "https://github.com/${{ vars.KB_REPO || 'cosdt/openeuler-docker-images-KonwledgeBase' }}.git"
```

只有**写回**（app note 直推、失败模式沉淀）需要 `KB_TOKEN`。未配置时：
读取照常工作，写入降级为告警，不影响流水线结果。检出失败也会降级
（`clone-retry` 的 `optional: "true"`），应用按默认预算继续跑。

写入 token 的取值顺序是 `KB_TOKEN` → `DISPATCH_TOKEN` → `github.token`。
`KB_TOKEN` 是你要配的那个；`DISPATCH_TOKEN` 只是预留回退（当前仓库并未配置），
两个 `workflow_call` 都显式声明了它们（未声明的 secret 即使调用方写了
`secrets: inherit` 也传不进来）。

**为什么建议 classic PAT**：KB 仓属于 `cosdt` 组织，fine-grained PAT 要选中
组织仓库必须先由 owner 批准请求；普通成员在批准前在下拉列表里看不到它。
classic PAT 勾 `repo` scope 即可读写本人已有权限的仓库，不需要审批。

知识库仓没有分支保护，所以 App note 默认走**直推**：升级/审计结束后把自动沉淀章节
提交并直接推到 `main`，省掉 PR 往返。若之后给该仓开启分支保护，把 `KB_DIRECT_PUSH`
关掉即可自动回到「推分支 + 开 PR」模式（PR 建不了时会降级为告警并附一键建 PR 链接）。

本地开发：把知识库克隆到任意目录并 `export KB_DIR=<path>`，或直接在单测里跳过
依赖真实笔记的用例（未检出时自动 skip）。

### 2.2 Secrets

在 **Settings → Secrets and variables → Actions → Secrets** 配置：

| Secret | 用途 | 必需 |
|--------|------|------|
| `GITCODE_TOKEN` | GitCode **统一 bot 账号**的 token：发 Issue 评论、docker / conda 提交代码与建 PR、打标签；该账号需具备目标仓（openeuler/openeuler-docker-images、openeuler/conda-ecopkgs）的协作者权限 | 必填 |
| `GITCODE_ISSUE_TOKEN` | **Issue 管理**专用 token：扫描 / 认领时读 Issue 与评论，以及修改标题 / 正文、流转 Issue 状态、关闭或新建 Issue（Issue 相关 `GET` / `PATCH` / 新建）。未配置时回退 `GITCODE_TOKEN`；发评论、提交代码、建 PR 仍走 `GITCODE_TOKEN` | 建议必填 |
| `AI_API_KEY` | **所有场景统一的模型 Key**（当前为火山引擎 API 网关 Key）；留空时回退 `DEEPSEEK_API_KEY` | 必填 |
| `DEEPSEEK_API_KEY` | 兼容别名：仅在未配置 `AI_API_KEY` 时作为 Key 使用 | 可选 |
| `DISPATCH_TOKEN` | CI 修复组件专用：触发本仓 `repository_dispatch`、读写 `ci-fix-log` 数据分支、checkout 源仓库、推送 fix 分支、创建 Fix PR（GitHub PAT，需 `repo` + `workflow` scope） | 使用 CI 修复组件时必填 |
| `CLAUDE_CREDENTIALS_JSON` | `AI_RUNNER=claude-code-account` 时的 Claude.ai OAuth 凭证 | 可选 |

> **必须开启 “Allow GitHub Actions to create and approve pull requests”**（组织或仓库 Settings → Actions → General）。关掉时 `github.token` 即使声明了 `pull-requests: write` 也只能读 PR，`publish_app_note.py` 会建不了 notes PR——此时脚本**不再判失败**，只把告警与一键建 PR 链接写进日志和 job summary，分支照常推上去，人工补 PR 即可。如果这个开关确实打不开，把告警里的 compare 链接点开手动建 PR。
>
> conda 渠道缺产物时的清单改动不受这个开关影响：它直接推到本仓 `main`（无分支保护），不再开 PR，见 [4.1](#41-触发与候选发现) 的 conda 回退说明。

> 场景一与场景二的所有 Agent 阶段（生成、x86/arm 容器重放、修复）都依赖该 Key。

### 2.3 Variables

在 **Settings → Secrets and variables → Actions → Variables** 配置：

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `MAX_PARALLEL_UPGRADES` | 场景二同一轮并发升级的应用数上限 | `2` |
| `UPGRADE_NEUTRAL_RUNNER_LABELS` | 场景二架构无关 Job（discover / open-pr / audit / summary / finalize / plan-repairs / conda 登记）的 runner 标签，JSON 数组 | `["self-hosted","Linux","oe-any"]` |
| `UPGRADE_RUNNER_LABELS` | 场景二 `create-image` 派发 Job 的 runner 标签，JSON 数组 | `["self-hosted","Linux","X64","oe-image-x86"]` |
| `SCENARIO_ONE_X64_RUNNER_LABELS` | 场景一 x86_64 阶段（prepare / x86 校验 / x86 清理）的 runner 标签，JSON 数组 | `["self-hosted","Linux","X64","oe-upgrade-x64"]` |
| `SCENARIO_ONE_ARM64_RUNNER_LABELS` | 场景一 aarch64 阶段（arm replay / arm 校验 / arm 清理）的 runner 标签，JSON 数组 | `["self-hosted","Linux","ARM64","oe-upgrade-arm64"]` |
| `SCENARIO_ONE_NEUTRAL_RUNNER_LABELS` | 场景一架构无关阶段（decide / package / 交付 / Issue 回写 / 清单登记 / seed）的 runner 标签，JSON 数组 | `["self-hosted","Linux","oe-any"]` |
| `SCENARIO_THREE_X64_RUNNER_LABELS` | 场景三 x86_64 阶段（prepare / x86 round 校验 / x86 清理）的 runner 标签，JSON 数组 | `["self-hosted","Linux","X64","oe-upgrade-x64"]` |
| `SCENARIO_THREE_ARM64_RUNNER_LABELS` | 场景三 aarch64 阶段（arm round 校验 / arm 清理）的 runner 标签，JSON 数组 | `["self-hosted","Linux","ARM64","oe-upgrade-arm64"]` |
| `SCENARIO_THREE_NEUTRAL_RUNNER_LABELS` | 场景三架构无关阶段（候选封存 / 交付 / Issue 回写）的 runner 标签，JSON 数组 | `["self-hosted","Linux","oe-any"]` |
| `GITCODE_BOT_USERNAME` | 统一 bot 账号名：docker 分支推送、conda fork（留空 `fork_repo` 时推导为 `<该账号>/conda-ecopkgs`）与 Issue trusted-author 共用 | _(无)_ |
| `AI_RUNNER` | 所有场景的 AI 后端：`opencode` / `claude-code-account` | `opencode` |
| `AI_MODEL` | 所有场景统一的模型名（`provider/model`） | `gateway/deepseek-v4-pro` |
| `AI_PROVIDER_ID` | 自定义 OpenAI 兼容服务商的 provider id（与模型名前缀一致） | `gateway` |
| `AI_TIMEOUT_MS` | 所有场景单次 Agent 调用超时（毫秒） | `10800000` |
| `GITCODE_FORK_REPO` | 场景二 / 四分支的推送去向（`owner/repo`）；留空则直推目标仓 | _(空)_ |
| `PR_COMMENT_ON_FAILURE` | CI 修复组件连续失败时是否回帖源 PR（回帖是 outward-facing 动作，故默认不回；覆盖位置：arm64 复验三轮失败、同一 PR 跑满 6 个 run 停手） | _(空)_ |
| `GIT_COMMIT_NAME` / `GIT_COMMIT_EMAIL` | 场景二升级 commit 的 git 身份 | `github-actions[bot]` / `...@users.noreply.github.com` |
| `OPENAI_BASE_URL` | 所有场景统一的模型 API 地址（OpenAI 兼容） | `https://st8tp3ajl0df3n8b8l8qu.apigateway-cn-beijing.volceapi.com/v1` |
| `UPGRADE_NEUTRAL_RUNNER_LABELS` | 场景二架构无关 Job（discover / open-pr / audit / summary / finalize / plan-repairs / conda 登记）的 runner 标签，JSON 数组 | `["self-hosted","Linux","oe-any"]` |
| `UPGRADE_RUNNER_LABELS` | 场景二 `create-image` 派发 Job 的 runner 标签，JSON 数组 | `["self-hosted","Linux","X64","oe-image-x86"]` |
| `UPGRADE_REPAIR_INSTRUCTIONS` | 验证失败后自动 repair 的默认说明（留空则 AI 按失败证据自行修复） | _(空)_ |
| `AUTO_REPAIR_UPGRADES` | 设为 `false` 关闭验证失败后的自动 repair | `true` |
| `CI_FIX_X64_RUNNER_LABELS` | CI 修复组件轻量 Job（prepare / 分析 / code-fix / 监控）的 runner 标签，JSON 数组 | `["self-hosted","Linux","X64","oe-image-x86"]` |
| `CI_FIX_AMD64_RUNNER_LABELS` | CI 修复组件 amd64 修复 Job 的 runner 标签（需 Docker + ≥4 CPU） | `["self-hosted","Linux","X64","oe-fix-amd64"]` |
| `CI_FIX_ARM64_RUNNER_LABELS` | CI 修复组件 arm64 首修 / 复验 Job 的 runner 标签（必须 arm64） | `["self-hosted","Linux","ARM64","oe-fix-arm64"]` |
| `CI_FIX_BUILD_CACHE_DIR` | arm64 复验的持久 BuildKit 层缓存目录（自托管机器上的路径，跨 run 复用；留空则退化为不缓存的 `docker build`） | `<runner.workspace>/ci-fix-buildkit-cache` |
| `CI_FIX_BUILDKIT_BUILDER` | 缓存用的 buildx builder 名（不存在则自动创建 docker-container builder） | `oe-ci-fix` |
| `ISSUE_POLL_RUNNER_LABELS` | Issue 轮询 / 回写 / 磁盘巡检轮询机 Job 的 runner 标签，JSON 数组；未设置时回退到下述默认值，线上实际取值见 hwy2 轮询机（ARM64） | `["self-hosted","Linux","X64","oe-issue-poll"]` |
| `RUNNER_DISK_MIN_FREE_GIB` | Runner 磁盘巡检的清理阈值（GiB） | `70` |

**所有场景共用一套服务商配置**，唯一事实来源是 [`scripts/lib/ai_provider.py`](scripts/lib/ai_provider.py)：模型、provider id、baseURL、API Key 与超时都从同一组环境变量解析。最少只需配置 `AI_API_KEY`（或兼容的 `DEEPSEEK_API_KEY`），其余参数都有默认值。

默认走**火山引擎 API 网关**（OpenAI 兼容模式）：`AI_MODEL=gateway/deepseek-v4-pro`、`OPENAI_BASE_URL=https://st8tp3ajl0df3n8b8l8qu.apigateway-cn-beijing.volceapi.com/v1`、Key 放 `AI_API_KEY`。`gateway` 不是 opencode 内置 provider，[`ai_provider.py`](scripts/lib/ai_provider.py) 会按 `AI_PROVIDER_ID` + `OPENAI_BASE_URL` 在 `OPENCODE_CONFIG_CONTENT` 里声明一个自定义 provider（`npm=@ai-sdk/openai-compatible`），Key 以 `{env:OPENAI_API_KEY}` 引用、不落明文。

`OPENCODE_MODEL` 保留为兼容别名：未设置 `AI_MODEL` 时生效。

已内置完整能力声明的模型：`glm-5.3`（256k 输入）、`deepseek-v4-pro`（1M 输入 / 384k 输出）与 `volcengine/deepseek-v4.1-flash`（thinking / reasoning_content 交错 / 工具调用）。其他模型只下发 `{"name": "<model-id>"}` 的最小声明；如需开启 thinking、图片输入或指定上下文长度，在 [`ai_provider.py`](scripts/lib/ai_provider.py) 的 `_MODEL_OPTIONS` 中补充。

换成其它 OpenAI 兼容服务商：改 `OPENAI_BASE_URL` + `AI_MODEL`（`<provider_id>/<model>`）+ `AI_PROVIDER_ID` 三者一致即可。若要用 opencode 内置 provider（如 `deepseek/…`、`anthropic/…`），把 `AI_MODEL` 前缀改成对应内置 id 即可——前缀与 `AI_PROVIDER_ID` 不一致时不会注入自定义 provider，会走 opencode 内置配置。

### 2.4 验证

部署完成后，从 Actions 页面手动运行 **Create New Images**，`operation` 选 `validate_only`：它跑完整生成与双架构验证链路，但不做任何 GitCode 写操作，用于确认 Runner、工具链与编排本身健康。

场景二的正式入口是 GitCode **`【自动升级需求】upgrade <app> to <version> on openEuler <version>` Issue**：标题给出应用名、目标版本与 openEuler 版本，正文用平铺字段给出上游证据（旧的 JSON 证据块仍可识别）。运行 `monitor_auto_upgrade_issues.yml` 认领待处理 Issue 后，把 `app` / `version` / `os_version` / `evidence` / `source_issue` 派发给 **App Version Upgrade**，流程口径是：Issue 证据 → 对比两个目标仓已有目录 → 驱动镜像构建与测试生成，最终是否通过由双架构构建与功能测试决定。也可手动触发该工作流，用 `app` 指定单个应用并给 `version` / `source_url`；手动路径不带证据时回落到最小 manual 证据，不传 `app` 即按清单全量扫描。`limit` 控制单轮最多升级几个应用。并发组按 `app` 隔离（`app-version-upgrade-<app>`，app 为空时按 ref）：逐 app 派发时不同应用并行、同一应用串行，避免固定并发组下排队 run 互相顶掉丢请求。

CI 修复组件（**Fix PR CI failures**）只保留手动 / 显式调用：`workflow_dispatch` 指定 `source_repo` / `pr_number` / `source_platform` 触发一次完整修复链（会真实写 fix 分支与 Fix PR），可用 `x64_runner_labels` / `amd64_runner_labels` / `arm64_runner_labels` 临时指定机器。**Watch CI failed PRs** 也只保留手动触发，不再有 cron。

### 2.5 单测门禁

[`unit-tests.yml`](.github/workflows/unit-tests.yml) 是仓库唯一的 `pull_request` / `push` 门禁，跑在 hwy2 的两个专用 `oe-unit-test` Runner 上（与镜像构建机和 Issue 轮询 Runner 隔离，单测只占轻量资源，不会被长构建卡住）。

| 触发 | 范围 | 耗时 |
|------|------|------|
| `pull_request` | 快速层 `pytest -m "not slow"`（976 个） | 约 15 秒 |
| `push` 到 `main` / 手动 | 全量 `pytest`（1599 个） | 约 4 分钟 |
| PR 下评论 `/retest` | 在该 PR 的 head 上重跑快速层 | 约 15 秒 |

分层由 [`tests/conftest.py`](tests/conftest.py) 自动完成：会 shell out 到进程（git / bash / docker）或依赖 POSIX 行为的测试模块打 `slow` 标记，快速层用 `-m "not slow"` 排除。读取真实知识库的 3 个用例需要 `KB_DIR`，知识库未检出时标记为 skip 而不是失败。

`/retest` 只接受 `OWNER` / `MEMBER` / `COLLABORATOR` 的评论，且只在 PR 下生效（普通 Issue 评论不触发）。`issue_comment` 事件跑的是默认分支上的 workflow 文件，所以该 job 显式检出 `refs/pull/<N>/head` 而不是默认分支代码。也可以直接在 Actions 页面用 **Run workflow** 手动触发，或在已跑过的 PR 上点 **Re-run jobs**。

注册 Runner（hwy2 上，root）：

```bash
./deploy/unit-test-runners/install.sh <github-token>
```

脚本向 GitHub 换取一次性注册令牌（只存在于进程内存，不落盘、不写日志），下载与本机架构匹配的 Runner，默认配置单个实例 `hwy2-unit-test-1` 并以 systemd 服务启动，缩容时会清理多余的 `hwy2-unit-test-N`。`REPO` / `RUNNER_HOME` / `COUNT` / `VERSION` / `RUNNER_USER` 可用环境变量覆盖。

本地跑同一套门禁：

```bash
python -m pytest -m "not slow"   # 快速层
python -m pytest                 # 全量
```

---

## 3. 场景一：Issue 驱动新增镜像

### 3.1 执行链路

```
monitor_auto_upgrade_issues.yml  (统一入口，由轮询机每 5 分钟派发)
   │ 扫描 GitCode 【自动升级需求】Issue → 认领 → 建立 TaskSpec
   ▼ workflow_dispatch
create_new_images.yml  (operation = scenario_one)
   ├─ prepare        解析 Issue、锁定工具链、生成第 1 轮候选
   │                  → phase1-replay（x86_64 容器内逐条重放，失败当场修）
   ├─ replay-aarch64 arm64 容器内 AI 重放同一份 Dockerfile，修架构差异
   ├─ round-1..4     调用 _create_new_image_rounds.yml，每轮：
   │                   x86_64 构建测试 ∥ aarch64 构建测试 → decide 汇总
   │                   未收敛且未终止 → Fixer 修复（每轮上限 3 次）→ 下一轮
   ├─ package        双架构同时通过 → 封存不可变候选与验证证据
   ├─ release        产出候选补丁与 PR 内容
   └─ deliver        推送 fork 分支 → 向目标仓创建跨仓 PR → 回写 Issue
```

**收敛规则：**

- 生成后先在 x86_64 容器里逐条重放，再在 arm64 容器里 AI 重放；两次重放共用同一套容器执行逻辑；
- 一轮同时验证两个架构，因此**通过的那一轮本身就是双架构证明**；
- 验证失败**不会让 Job 失败**——decide 阶段需要读到两份报告才能裁决，失败的构建也必须交出证据；
- 4 轮仍未收敛 → 终止状态 `失败`，保留全部证据。

### 3.2 四种 operation

`create_new_images.yml` 用一个显式的 `operation` 输入区分用途，避免"同一个按钮做不同的事"：

| operation | 是否调用 AI | 是否写 GitCode | 用途 |
|-----------|:----------:|:-------------:|------|
| `validate_only` | ✓ | ✗ | 默认 operation；完整验证，停在交付之前 |
| `scenario_one` | ✓ | ✓ | 生产入口，从 GitCode Issue 认领并在同一次运行内交付 |
| `resume` | ✓ | 视续跑点 | 从上一次运行的某一轮或 package 阶段续跑 |
| `fork_pr` | ✗ | ✓ | 交付一个已验证的候选 |

`resume` 通过 `source_run_id`（也支持 `issue:<number>` 形式）与 `resume_from`（`1`–`4` 或 `package`）定位续跑点。

### 3.3 Agent 分工

| Agent | 职责 | 对抗关系 |
|-------|------|---------|
| [`image-creator.md`](.github/agents/image-creator.md) | 按目标仓规范生成 Dockerfile、`meta.yml`、README、`doc/image-info.yml`；随后在 x86_64 / arm64 容器里逐条重放 Dockerfile | 无 QA 语义复核，直接进确定性门禁 |
| [`testcase-creator.md`](.github/agents/testcase-creator.md) | 生成共享测试入口 `tests/test.sh` 与可选辅助函数 | 被 Testcase QA 质疑 |
| [`testcase-qa.md`](.github/agents/testcase-qa.md) | 对抗式复核测试语义与证据链 | Creator → QA1 → 修正 → QA2；分歧不 veto |
| [`code-fixer.md`](.github/agents/code-fixer.md) | 依据结构化失败证据做最小范围修复，内置故障诊断 | 仅在本地验证失败后介入 |

**容器重放：** `prepare` 在 x86_64 上把 Dockerfile 指令逐条执行、失败当场修；`replay-aarch64` 在 arm64 上对同一份文件再做一次完整重放，只修架构差异。两次都允许修改 `Dockerfile` 与 `tests/test.sh`，通过后才进入双架构原生构建。

**镜像侧为什么没有 QA？** 镜像语义复核被确定性检查取代——镜像预检、身份契约、hadolint 在 Testcase Creator 启动前完成。固定 UID/GID 因缺少语义证明链而被禁止，只允许动态身份或复用基础镜像已有身份。

---

## 4. 场景二：应用自动升级

> 取代社区 anitya + easysoftware-autoupgrade 的升级链路。正式入口是 GitCode `【自动升级需求】upgrade <app> to <version> on openEuler <version>` Issue：目标版本与上游证据都由 Issue 提供；Dockerfile 由 AI 按 Issue 证据与上游源码生成，不做版本串机械替换。手动触发时版本由清单或参数手动维护。

### 4.1 触发与候选发现

唯一入口是 [`monitor_auto_upgrade_issues.yml`](.github/workflows/monitor_auto_upgrade_issues.yml)：扫描标题以 `【自动升级需求】` 开头的 Issue（三个场景统一前缀），认领后按后缀分发给对应工作流；命中跳过列表（`scripts/lib/issue_lifecycle.py` 的 `SKIPPED_ISSUE_APPS`，当前为 `chromium`）的 Issue 不派发工作流，直接评论说明并关闭；旧标题对应的两个监控工作流已删除，不再识别旧格式。正文用两列 Markdown 表格（`| 字段 | 值 |`，推荐）或平铺字段（每行 `字段: 值`）描述上游证据（`软件名` / `源码仓库` / `软件版本` / `门禁路径` / `中游检查点` / `安装候选` 等，表格中留空的字段写 `（空）`），旧的证据 JSON 块仍可识别；完整格式、字段约束与拒绝原因见 [`docs/issue-guide.md`](docs/issue-guide.md)。解析后归一化成 `evidence` 输入透传。

工作流也可手动触发：

| 输入 | 含义 |
|------|------|
| `app` | 只处理这一个应用（留空 = 扫描全部应用） |
| `version` | 手动指定目标版本（配合 `app` 使用） |
| `tag` | 手动指定版本对应的上游 tag（留空则不校验 tag） |
| `source_url` | 手动指定上游仓库 HTTPS 地址（配合 `version`） |
| `os_version` | 目标 openEuler 版本（同时约束 docker 目标目录与 conda 登记段；留空则沿用仓库里该应用/包的最新版本段） |
| `evidence` | Issue 证据归一化后的 JSON（由 `issue-dispatch` 自动填写；手动触发留空） |
| `source_issue` | 来源 GitCode Issue 编号（由 `issue-dispatch` 自动填写） |
| `apps_file` | 本轮使用的软件清单（留空 = `config/upgrade-apps.yml`；可指向 `config/upgrade-apps-l5.yml` 等子集） |
| `limit` | 本轮最多升级几个应用（`0` = 不限） |
| `audit_limit` | 本轮最多审计几个「目标版本已存在」的应用（`0` = 不限） |
| `runner_labels` | 架构无关 job（发现 / 汇总 / 回写）的 runner 标签（JSON 数组，留空 = 变量 `UPGRADE_NEUTRAL_RUNNER_LABELS` / 默认 `oe-any`） |
| `x64_runner_labels` | x86_64 构建 / 验证 runner 标签（JSON 数组，留空 = 变量 `UPGRADE_X64_RUNNER_LABELS` / 默认 `oe-upgrade-x64`） |
| `arm64_runner_labels` | aarch64 构建 / 验证 runner 标签（JSON 数组，留空 = 变量 `UPGRADE_ARM64_RUNNER_LABELS` / 默认 `oe-upgrade-arm64`） |
| `max_parallel` | 单轮最多并发几个应用（留空 = 变量 `MAX_PARALLEL_UPGRADES` / 默认 `4`） |

> 升级验证用统一标签 `oe-upgrade-x64` / `oe-upgrade-arm64` 圈定本仓的构建机（**每台机器只保留一个 runner 实例**），避免误调度到其他仓库共用 `self-hosted,Linux,X64` 的临时 Runner；这些实例额外带 `oe-any`，供架构无关 Job 跨架构抢空闲机器。一台 Runner 同时只跑一个 Job，`max_parallel` 与实例总数对齐即可吃满机器。

`discover` job 浅克隆目标仓后调用 [`upgrade_scan.py`](scripts/harness/upgrade_scan.py)，只做本地目录对比，不访问外部版本服务：

- Issue 驱动时，版本来自 Issue 标题、证据来自 Issue 正文（`--evidence`），扫描阶段只负责定位两个目标仓里的目录、判断目标版本是否已存在；证据只作用于同名应用；
- 手动触发时，软件清单来自 [`config/upgrade-apps.yml`](config/upgrade-apps.yml)（人工维护，**不遍历目标仓**）；清单项包含 `name`（软件名）、`app`（目标仓目录名）、`domain`（目标仓一级目录），以及手动维护的 `version`（目标版本）、`source_url`（上游仓库 HTTPS 地址）和可选的 `tag`；
- 清单项的 `aliases`（可选，名字列表）用于 Issue / 看板的软件名与清单名不一致的情况：`app_filter`、单应用 Issue 与证据匹配都会命中别名，例如 `cpython` 命中 `name: Python`（`docker.app: python`）；
- 缺 `version` / `source_url` → 跳过并记录原因；`version` 为 `Undefined` / `latest` 等占位值、或纯数字版本低于仓库现有版本 → 跳过，避免降级 PR；
- 清单里的软件在 docker 目标仓没有镜像目录（包括配置了缺失的 `docker` 目录、只有 `conda` 目标且按清单名/别名/conda 包名在 docker 仓查不到同名镜像）→ 统一进入新建矩阵触发场景一创建镜像；只有 conda 目标的条目会按清单名生成新镜像目录（领域先由 AI 分类、成功后补写清单 `docker` 目标）；目标分支已有同名升级分支的 open PR → 跳过；
- Issue / 手动指定的软件**不在清单里**且 docker 仓没有目录 → 同样由 AI 分类业务领域（缺凭证/失败回退 `Others`），调用场景一的 `create_new_images.yml`（`scenario_one`）新建镜像；等待本次派发的场景一运行成功（生成 PR）后，才由 [`upgrade_new_image.py`](scripts/harness/upgrade_new_image.py) 把 `{name, docker: {app, domain}}`（找到同名 conda 包时附带 `conda`，有上游地址时附带 `source_url`）写入本仓 `config/upgrade-apps.yml` 并直推 `main`；场景一失败或等待超时则整轮失败，清单不落盘；
- 清单项带 `create: {app, domain}`（两库都没有、需先用场景一新建镜像，也用于 conda 渠道缺产物时的回退）时产出新建矩阵；目标仓已有该应用任意版本的 open PR（按 `auto/new-image/<app>/` 分支前缀匹配，覆盖回放分支与 `-e2e-<run>-a<attempt>` 交付分支，分页查询全部 open PR）时跳过，避免同一应用在途期间重复派发场景一。conda 渠道缺产物（anaconda.org 无目标架构产物）时，回退逻辑在本仓清单补 `create` 后**直接推到 `main`**，不再开 PR；推送前必须先重放到最新 `main`，被拒就重放重试，最后以 `ls-remote` 确认 base 已包含该提交，确认不了就判本轮失败；
- 目标版本目录已存在 → **不跳过**，产出 `audits` 条目交给 AI 审计；否则产出 `{app, domain, version, os_version, source_url, evidence}` 升级矩阵，`os_version` 优先用 Issue / 手动指定的目标版本，缺省时沿用该应用最新的 os 目录；Issue 驱动时 `evidence.source` 为 `gitcode-issue`，手动路径为 `manual`。

### 4.2 单应用升级链路

每个应用由可复用组件 [`_upgrade_app.yml`](.github/workflows/_upgrade_app.yml) 独立执行（一应用一 PR，互不影响）：

```
prepare            完整克隆目标仓 → AI 依证据生成 Dockerfile → 缺测试则补 tests/test.sh → 确定性落盘 → commit → 推分支
   ↓
replay-aarch64     同一份 Dockerfile 在 arm64 容器里再完整重放一遍，修架构差异（无差异则不改分支；repair 模式跳过）
   ↓
validate-x86_64    x86_64 原生构建 + 功能测试（flow.py phase1-native-validate）
validate-aarch64   aarch64 原生构建 + 功能测试（与 x86 并行）
   ↓ 两者都通过
open-pr            跨仓 PR：变更说明 + 功能测试状态 + 本次运行链接
   ↑
plan-repairs/repair 任一验证失败时自动挑出失败应用，在原分支上修一轮后重新验证
```

- **Dockerfile 生成**（[`upgrade_apply.py`](scripts/harness/upgrade_apply.py)）：把旧版本 Dockerfile、目标版本、上游地址与 Issue 提供的证据包（`support_level`、`check_id`、`test_depth`、`ci_workflows`、`install_candidates` 等）一起注入升级 Agent，参考上游源码重新生成完整 Dockerfile；**不做版本串机械替换**，生成结果缺目标版本号或 `FROM` 即失败。
- **安装方式**（`install_candidates`）：候选安装方式，供 Dockerfile 生成参考；最终采用 `binary` 还是 `source` 由 Agent 根据该版本实际可用的产物和最终 Dockerfile 决定。选择只作用于 Dockerfile，不改测试脚本与元数据。
- **PR 元数据**：PR 标题统一为 `【自动升级】[kunpeng-install:<source|binary>] add|upgrade <app> <version> on openEuler <os>`，标记放在 `【自动升级】` 之后；场景二升级/审计修复取 Agent 根据最终 Dockerfile 返回的 `install_mode`，场景一新增镜像由 Image Creator Agent 在输出 JSON 中声明 `install_mode` 并随候选包写入 manifest，场景三 openEuler 升级根据最终 Dockerfile 自动判断 `source`/`binary`；场景二 conda 登记/用例补齐的标题不携带该标记（`【自动升级】add <package> [version] on openEuler <os>`）。`add` 用于场景一新增镜像与 conda 版本登记，`upgrade` 用于应用升级、审计修复与场景三 openEuler 升级；commit message 为 `feat: upgrade <app> to <version>`，含软件与版本。
- **双架构容器重放**：首次升级时，生成阶段先在 x86_64 容器里把候选 Dockerfile 逐条跑通，随后在 arm64 Runner 上用同一份文件再做一次完整重放（[`upgrade_repair.py --mode replay`](scripts/harness/upgrade_repair.py)）；只修架构相关问题，没有差异时不产生空提交。repair 模式只修一轮，修复本身已在 x64 prepare 里做过容器重放，不再重复 arm64 重放。
- **确定性落盘**（[`version_upgrade.py`](scripts/lib/version_upgrade.py)）：把该应用最新的 `{old_version}/{os}/` 复制为 `{new_version}/{os}/`，写入 AI 生成的 Dockerfile，更新应用根目录 `README.md` / `doc/image-info.yml` 的版本号，并向 `meta.yml` 追加 `{new_version}-{oe_tag}` 条目。失败时清理半成品目录。

  `doc/image-info.yml` 遵循「**有则必写，无则跳过**」：文件存在时，新版本行必须先复制一条已有版本表行再替换版本串；如果该应用目录名不是版本表里的形态（例如 scann 的目录是提交短哈希、还混有一个纯数字目录），就改用版本表里真实存在且与目标最接近的行当模板。连模板都找不到时**直接失败并回滚**，绝不产出「PR 正文声称已登记、实际没写」的分支。文件不存在则跳过，不影响升级。
- **补测试**：应用没有 `tests/test.sh` 时调用 `testgen_generate.generate_test_script`，把上游证据作为额外上下文；生成失败**不阻断**升级，PR 正文标注「测试脚本待补」。
- **双架构原生验证**：x86_64 / aarch64 各自真实构建并跑功能测试，不使用 QEMU；任一架构失败则不开 PR，证据留在 artifact，分支保留供自动/人工修复继续处理。
- **App note 自动沉淀**：升级、修复、审计 Agent 都会在 JSON 里返回 `app_note`；流水线把本次经验写入 [`app-notes/<app>.md`](https://github.com/cosdt/openeuler-docker-images-KonwledgeBase/tree/main/app-notes) 的「自动沉淀」章节。同一 `version/os_version` 原地替换，人工正文与 YAML front matter（构建预算等）保持不变；note 推到 `auto/app-note/<app>` 分支并开独立 notes PR，不阻塞升级 PR。仓库需允许 GitHub Actions 创建 PR（`Settings → Actions → General`），发布步骤失败只记日志、不影响升级结果。
- **分支**：`auto/version-update/<app>/<version>-<oe_tag>`，推送到 `GITCODE_FORK_REPO`（留空则直推目标仓），再从 fork 向目标仓提跨仓 PR。
- **多 openEuler 版本升级**：标题里的 openEuler 版本是必须完成的目标；该分支通过双架构验证后（首轮或自动 repair 轮均可），流水线会按 [`config/supported-os.yml`](config/supported-os.yml) 中的其他长期支持版本批量调用升级 Agent 生成对应 Dockerfile，各自推送独立分支并做一轮双架构验证，通过后按 `{app, version, openEuler}` 各开一个 PR。其他版本生成或验证失败只记录结果，不开 PR、不进入自动修复，也不阻塞标题版本；Issue 与运行摘要按 openEuler 版本中性列出结果。

### 4.3 验证失败后的自动修复

`upgrade` 或 `audit` 有任何应用在**重放/验证阶段**失败时，同一轮里的 `plan-repairs` 会查 Actions jobs 列表，挑出 `Upgrade <app> / Replay|Validate *` 与 `Audit and fix <app> / Replay|Validate *` 失败的 app（prepare / 审计修复本身失败不修，因为分支还没推上去），再用 `repair_run_id=<本次 run id>` 自动调用 `_upgrade_app.yml` 的 repair 模式：

- 只修**一轮**：`plan-repairs` 不依赖 `repair`，修复后的验证再失败不会继续自动重试；
- 修复说明取自 Variable `UPGRADE_REPAIR_INSTRUCTIONS`（可留空，AI 按失败证据自行判断）；
- 分支不重建，修完直接重新走双架构验证与 open-pr；
- 两条链路的分支命名不同（`auto/version-update/...` 与 `auto/image-audit/...`），repair 会依次尝试，artifact 也按通配取回；
- 设 `AUTO_REPAIR_UPGRADES=false` 可关闭自动修复。

人工兜底入口是 [`repair_upgrade.yml`](.github/workflows/repair_upgrade.yml)（手动触发，可指定具体修复说明，也可对自动修复失败的结果再修一轮）：

| 输入 | 含义 |
|------|------|
| `source_run_id` | 失败的升级运行 ID（artifact 名称里的 run id） |
| `app` | 要修复的应用名 |
| `instructions` | 给 AI 的修复说明（失败原因判断、希望保留/调整的构建步骤），可留空 |

它复用 `_upgrade_app.yml` 的 repair 模式：下载失败运行的 `task-spec` 与双架构 evidence（含诊断日志尾部），由 [`upgrade_repair.py`](scripts/harness/upgrade_repair.py) 在**已有的升级分支**上修复 `Dockerfile` / `tests/test.sh` 并推回同一分支，然后走同一套双架构验证与开 PR。分支不存在时直接报错——repair 只修复已有分支。

### 4.4 已是最新版本的审计与修复

Issue（或手动清单）给出的目标版本已在目标仓时不跳过，由 [`_audit_app.yml`](.github/workflows/_audit_app.yml) 审计并修复（独立分支 + PR，不直接改主分支）：

```
clone 目标仓 → 确定性检查 → upgrade_auditor Agent → upgrade_fixer Agent
→ 更新 Dockerfile / doc/image-info.yml → 补齐 meta.yml / README 版本登记
→ 推 auto/image-audit 分支
→ x86_64 + aarch64 原生构建与功能测试 → 两个架构都通过才开 PR
```

- **确定性检查**（[`upgrade_audit.py`](scripts/harness/upgrade_audit.py)）：`ARG VERSION` / `ARG TAG` / `git clone -b` 是否指向清单版本与 tag、`meta.yml` 是否登记该版本、是否存在 `tests/test.sh`、是否使用 `EXPECTED_VERSION`，以及 `doc/image-info.yml` 是否合法、是否包含目标版本与测试脚本命令。
- **版本目录锁定**：审计只针对清单目标版本自己的目录（[`testgen_scan.version_dockerfile`](scripts/harness/testgen_scan.py)）；应用同时存在 `master` 这类浮动目录时，不会被字典序更大的目录顶掉。
- **版本登记同步**（[`version_upgrade.ensure_version_registered`](scripts/lib/version_upgrade.py)）：修复落盘后确定性补齐 `meta.yml` 的 `<version>-<oe_tag>` 映射，以及 README / `doc/image-info.yml` 缺失的版本行；旧版本行保留。CI 以 `meta.yml` 决定构建目录。
- **AI 审计**（[`upgrade-auditor.md`](.github/agents/upgrade-auditor.md)）：判断 Dockerfile 是否有问题、是否按上游证据构建、构建出的镜像版本是否正确、测试脚本是否足够；输出 `ok / issues / critical` 与逐条问题。
- **AI 修复**（[`upgrade-fixer.md`](.github/agents/upgrade-fixer.md)）：修正 Dockerfile 的版本/tag/构建源，并按测试脚本更新 `doc/image-info.yml` 的 `usage`、`tags` 与结构；修复结果先过确定性校验，再ersion>` 分支。
- **双架构原生校验**：与升级链路一致，修复分支在 x86_64 / aarch64 各自真实构建并跑功能测试，任一架构失败都不开 PR（证据留在 artifact），避免把编译错误丢给目标仓 CI 再回流。
- **报告**：`audit.json`、`audit.md` 写入 job summary 与 artifact；没有实际改动时只出报告，不开 PR。
- **本地试跑**：`upgrade_audit.py --item '<audit item>' --repo source-repo --dry-run` 只跑确定性检查；加 `--deliver` 会调用 AI 修复并推送/开 PR；`--prepare` 只推分支（工作流用），`--open-pr --delivery <delivery.json>` 在校验通过后开 PR。

### 4.5 升级证据

升级证据来自触发 Issue 的正文：

- Issue 正文用两列表格或平铺字段描述证据：`软件名` / `源码仓库` / `软件版本` 必填，`上游支持检查点`、`中游检查点`、`安装候选` 三组可整组省略（表格里写 `（空）`）；旧的 JSON 块仍可识别。字段约束见 [`docs/issue-guide.md`](docs/issue-guide.md)；
- [`parse_issue.py`](scripts/harness/parse_issue.py) 把表格 / 平铺字段组装成与旧 JSON 等价的结构并校验必填项，要求软件名 / 版本一致；[`upstream_evidence.py`](scripts/lib/upstream_evidence.py) 把它归一化为 `source=gitcode-issue` 的证据包，保留原始字段；
- [`upgrade_scan.py`](scripts/harness/upgrade_scan.py) 只在应用同名时把该证据写入升级矩阵，其它条目仍回落到 `source=manual`；
- 证据只进入 Dockerfile 生成提示与测试生成提示，**只作参考，不参与门禁**；PR 正文不展开证据，只附本次 GitHub Actions 运行链接。上游版本是否真实可用，由 AI 生成与双架构构建/功能测试兜底验证。
- `install_candidates` 是候选安装方式，最终由 Agent 按实际 Dockerfile 决定 `install_mode`；升级 PR 标题携带该方式对应的 `[kunpeng-install:<source|binary>]` 标记。

### 4.6 PR CI 修复组件（手动）

入口是 [`ci_fix_pipeline.yml`](.github/workflows/ci_fix_pipeline.yml)，真正链路在可复用组件 [`_ci_repair.yml`](.github/workflows/_ci_repair.yml)。`workflow_dispatch` 指定 `source_repo` / `pr_number`，或 `repository_dispatch`（`run-ci-fix`）由外部系统显式调用；Monitor [`monitor_ci_failed_prs.yml`](.github/workflows/monitor_ci_failed_prs.yml) 只保留手动触发，**不再有 cron 自动轮询**。需要批量重扫时人工运行 Monitor。

#### 4.6.1 单 run 串行的修复链路

[`ci_fix_pipeline.yml`](.github/workflows/ci_fix_pipeline.yml) **一次 run 跑完整个修复**（与场景一 `create_new_images.yml` 同构），修复轮次是显式 job，不是隐式 dispatch：

```
prepare                   解析入口、现查 PR 元数据（标题 / head SHA / base 分支）
   ↓
ci-log-analysis           失败架构日志 + PR diff + 知识库 → AI 诊断报告（写入 ci-fix-log）
   ↓
Round 1: fix and verify   arm64 首修 → amd64 续修 → arm64 确定性复验
   ↓ 复验失败（仍有预算）
Round 2: fix and verify   amd64 回修（架构中立）→ arm64 复验
   ↓ 复验失败
Round 3: fix and verify   amd64 回修 → arm64 复验（预算用尽即终止，run 标红）
   ↓ 任一轮复验通过
code-fix                  最终 Dockerfile 作为最小 diff 落回源码 → commit → push → Fix PR
```

每轮修复由 [`_ci_fix_round.yml`](.github/workflows/_ci_fix_round.yml) 组件承担（仿场景一的 `_create_new_image_rounds.yml`）：

| 轮次 | Runner | 执行内容 |
|------|--------|----------|
| Round 1 | arm64 → x86 → arm64 | arm64 首修（容器内逐条执行、失败即修）→ amd64 续修 → arm64 从零 `docker build` 复验 |
| Round 2 / 3 | x86 → arm64 | 在 arm64 冻结版之上回修（修复必须架构中立或加架构守卫）→ arm64 复验 |

**轮次怎么推进：** 复验把 `verify_passed` 交给 workflow——失败且仍有预算时开下一轮（job 名字里直接写着第几轮），预算用尽（`MAX_VERIFY_ROUNDS=2`，合计 3 轮）时该轮 job 失败、链路终止并保留证据。跨周期预算按 run 计数：同一 PR 最多 6 个 run，是第几次修复写在 run 标题的 `attempt` 上（`ci-fix PR#1234 · attempt 3 · <repo>`）；跑满 6 次即停止重试并在源 PR 上提示人工。

**日志抓取策略：** 从 PR 评论表格逐行（`<tr>`）解析，排除 `/trigger/`、`/gate/`、`/pre-check/` 编排层 URL，只取同行带 FAILED 标记的架构构建 URL，并按架构标识加权评分；日志取末尾 500 行（失败几乎总在尾部）。重试时 CI 结果表格出现在 Fix PR 评论中，会自动切换到 Fix PR 编号查询。若日志末尾是 `Finished: SUCCESS` 却仍带 `ci_failed` 标签，说明拉到的是编排层日志，诊断报告会标记「证据不足」而不是猜根因。

#### 4.6.2 Agent 分工

| Agent | 职责 |
|-------|------|
| [`ci-failure-analyst.md`](.github/agents/ci-failure-analyst.md) | CI 失败诊断师：错误类型分类、前置一致性检查、结构化诊断报告 |
| [`dockerfile-builder.md`](.github/agents/dockerfile-builder.md) | 容器构建修复工程师：起容器 → 逐条执行 → 失败即修 → 反推 Dockerfile → `docker build` 验证（最小 diff + 双架构约束） |

两个 Agent 只产出报告与 Dockerfile，不做任何 git / 平台写操作；写操作集中在 `code-fix` 阶段由确定性代码执行。

#### 4.6.3 数据分支与知识库

| 分支 | 内容 |
|------|------|
| `main` | 工作流代码；知识库已移出本仓，见独立知识库仓 |
| `ci-fix-log` | `{pr-number}/ci-analysis.md`（诊断报告）+ `fix-summary.md`（修复摘要） |

修复通过 CI 后，再次手动运行 Monitor 会把该 PR 的诊断与修复摘要追加进知识库；下次诊断时作为历史模式注入提示，同类问题置信度显著提升。

#### 4.6.4 本地验证

```bash
python -m pytest tests/test_ci_fix_workflow.py tests/test_ci_gitcode_api.py \
  tests/test_fix_pr_body.py tests/test_process_pr_events.py \
  tests/test_build_runner.py tests/test_build_fix_feedback.py \
  tests/test_opencode_run.py tests/test_stage_common.py -v
```

覆盖编排结构（单 run 串行、轮次门控）、URL 评分与日志抓取、Fix PR 标题/正文生成、跳过规则、Dockerfile 解析/定位/diff、复验结果的轮次交付。

---

## 5. 场景三：openEuler 版本升级

上游应用版本升级由[场景二](#4-场景二应用自动升级)承接。场景三只处理「存量应用补齐新 openEuler 版本」：在既有应用下新增 `<app-ver>/<oe-ver>/Dockerfile` 目录并追加 `meta.yml`，测试复用应用级共享入口。

**触发：GitCode `【自动升级需求】upgrade openEuler to <版本>` Issue。** 标题固定为 `【自动升级需求】upgrade openEuler to <版本>`；正文给出目标版本与作用域：

```markdown
标题：【自动升级需求】upgrade openEuler to 24.03-LTS-SP4

正文：
| 字段 | 值 |
| :--- | :--- |
| **openEuler 目标版本** | 24.03-lts-sp4 |
| **领域** | HPC |
```

正文也兼容旧的平铺写法（`openEuler 目标版本（Target openEuler Version）` 与 `Scope`）。`领域`（旧字段 `Scope`）只接受 `AI` / `Bigdata` / `Cloud` / `Database` / `HPC` / `Others` / `Storage`，多个领域用逗号分隔，留空或 `all` 表示全部。标题与正文的版本必须一致，否则 Issue 被拒绝并回帖原因。

| 工作流 | 触发 | 职责 |
|--------|------|------|
| [`dispatch_oe_upgrade_tasks.yml`](.github/workflows/dispatch_oe_upgrade_tasks.yml) | 手动 `workflow_dispatch` | 独立手动派发器：读取跟踪 Issue 或输入的版本/领域，克隆目标仓生成固定 `base_sha` 的任务清单，按列表直接派发 `oe_upgrade_worker.yml`；不运行控制器、不写规划/汇总评论 |
| [`oe_upgrade_worker.yml`](.github/workflows/oe_upgrade_worker.yml) | 由派发器 `workflow_dispatch` | 单任务执行：prepare（校验并复用既有共享测试 → 确定性生成候选 → 门禁 → x86_64 容器重放）→ replay-aarch64（aarch64 容器重放并修架构差异）→ round-1..4 双架构校验与有界修复 → package-candidate 封存 → deliver 推分支开 PR（关联跟踪 Issue，不因单个 PR 合入关闭整批 Issue）→ finalize 成功/失败都回写 Issue 结果 |
| [`schedule_oe_upgrade_tasks.yml`](.github/workflows/schedule_oe_upgrade_tasks.yml) | 手动 `workflow_dispatch`（备用入口） | 按仓库变量 `OE_UPGRADE_TRACKING_ISSUE_NUMBER` 触发手动派发器 `dispatch_limit=1`，逐个补充新任务；实际每 5 分钟定时由 hwy2 上的 `oe-upgrade-dispatch.timer` 触发 |
| [`monitor_oe_upgrade_issues.yml`](.github/workflows/monitor_oe_upgrade_issues.yml) | 手动 `workflow_dispatch`（保留） | 旧版活动控制器（会写规划/汇总评论）；场景三日常调度已改走独立手动派发器，不再自动触发 |

**定时来源。** GitHub Actions `schedule` 的 `*/10` 存在延迟和漏触发，场景三改用 hwy2 上的 `deploy/oe-upgrade-dispatch/oe-upgrade-dispatch.timer`（`OnCalendar=*:0/5`，`AccuracySec=1s`）调用 GitHub API 每 5 分钟派发 `dispatch_oe_upgrade_tasks.yml`（`dispatch_limit=1`）；GitHub 侧不再配置 `schedule`。

**认领与派发分离。** `monitor_auto_upgrade_issues.yml` 扫描到场景三 Issue 后只认领并回评「已认领」，不会自动触发控制器或派发器；后续交付由维护者手动触发 `dispatch_oe_upgrade_tasks.yml`（全部输入留空时按仓库变量 `OE_UPGRADE_TRACKING_ISSUE_NUMBER` 与 Issue 标题/正文解析目标版本和领域）。

**并行与节流调度。** 首次手动触发派发器可用默认 `dispatch_limit=6` 同时启动 6 个任务，之后由 hwy2 上的 `oe-upgrade-dispatch.timer` 每 5 分钟补充派发 1 个新任务（GitHub job 内部仍可按 `dispatch_limit` 批量，但定时器固定传 `1`）；每个任务对应一个独立 worker run（`task_display` 唯一并发组）。`skip_single_arch=true` 会仅调度同时支持 `x86_64` 与 `aarch64` 的任务。派发器生成的任务清单写入 `oe-upgrade-dispatch-<run_id>` artifact，后续手动触发可按同一 `base_sha` 复用同一任务列表。

**双架构容器重放。** prepare 阶段在 x86_64 容器里对确定性候选执行 `phase1-replay`，replay-aarch64 在 arm64 容器里对同一份候选再次重放并只修架构差异；只有双架构重放通过后才进入原生 round 校验；仅支持 x86_64 的任务跳过 arm64 重放，直接由 prepare 产出 round-1 候选。

**请求在活动期间保持稳定。** 每批派发固定一个目标仓 `base_sha`，该批 worker 都克隆同一个 SHA（可用仓库变量 `OE_UPGRADE_BASE_SHA` 固定多批共用同一基线，留空则使用当次 master HEAD）；`request_key = sha256("oe-upgrade\0{issue}\0{oe_version}")[:16]`、`task_key = sha256("oe-upgrade\0{mdu_path}\0{version}\0{os_version}")[:16]`，共同构成 run 名称与任务命名空间。

**测试脚本直接复用。** 场景三复用存量应用已有的 `<mdu>/tests/test.sh` 并校验运行时契约，不生成新测试；测试缺失时跳过测试继续执行，契约不通过时该任务失败。

**双架构与修复。** 每个 round 在 `oe-upgrade-x64` / `oe-upgrade-arm64` 上原生构建并运行共享测试，同一候选在两个架构都通过才算收敛；失败由 Fixer 有界修复，最多 4 轮后停止并保留证据。

**失败与跳过。** 每个 worker 无论成功还是失败都会在跟踪 Issue 回写结果：成功评论包含 PR 链接并确认 PR 已关联 Issue，失败评论记录原因与运行证据；目标分支已有同名 PR 或已失败标记的任务不会重复派发。PR 创建时始终关联跟踪 Issue，但关闭关联 Issue 的能力显式关闭（`--no-close-related-issue`），避免单个 PR 合入就关掉整批 Issue。派发器不回写规划失败/活动汇总评论。

---

## 6. 系统设计要点

### 6.1 确定性与不确定性的分界

- **主流程必须由确定性代码承载**：输入解析、变更边界、构建测试、结果聚合与交付全部是可测试的 Python，不交给 Agent 判断；
- **Agent 只处理不可预见的部分**：上游研究、Dockerfile 编写、测试语义、故障修复；
- **任务契约（TaskSpec）是唯一事实来源**：应用、版本、源码引用、目标路径与允许修改范围在运行开始时固定，Agent 与后续所有阶段都以它为准。

### 6.2 权限与写操作隔离

Agent 在生成与修复阶段**不持有任何仓库写能力**：

- 不得执行 `git commit` / `git push` 或任何仓库、API 写操作；
- 不得读取、输出或提及环境中的凭据；
- 不得修改 whitelist 之外的文件；
- 不得禁用 lint 规则、删除或弱化测试、修改 CI 配置。

Git 与平台写操作集中在验证完成后的交付阶段，由确定性代码执行。

### 6.3 失败显式化

不通过弱化测试、吞退出码或伪造健康检查制造成功。自动修复无法收敛时**停止并保留证据**，而不是降低标准让流水线变绿。诊断证据不足时（例如日志与状态互相矛盾）会主动标记，而不是猜一个根因。

### 6.4 只能新增，不能修改

存量镜像目录视为只读，由四层机制保证：

1. `git diff --name-only origin/main...HEAD` 差分检查，拒绝对已有文件的修改；
2. `meta.yml` 与 `README.md` 为例外，但仅允许末尾追加，且经结构化解析验证；
3. 幂等检查：解析已有 `meta.yml`，确认 `<app-ver, oe-ver>` 组合尚不存在；
4. PR 去重：提 PR 前遍历目标仓 open PR，按标题精确匹配。

---

## 7. 产物规范

### 7.1 最小目录单元（MDU）

```text
<domain>/<app-name>/
├── README.md                  # 快速参考、Tag 表、使用方法、FAQ
├── meta.yml                   # Tag → Dockerfile 路径映射
├── doc/                       # 软件中心展示（必选；无官方图时用白底黑字软件名占位图）
│   ├── picture/logo.png
│   └── image-info.yml         # 展示字段 + upstream 监控配置
├── tests/                     # 应用级共享测试套件
│   ├── test.sh                # 唯一功能测试入口
│   └── test_helpers.sh        # 可选
├── results/<app-ver>/<oe-ver>/ # 双架构测试结果，只增不改
└── <app-ver>/<oe-ver>/
    └── Dockerfile
```

### 7.2 为什么测试用例按应用共享，而不是按版本复制

- 一处修复，所有版本受益；按版本复制则 N 份需要同步；
- 同一套标准便于横向比较，版本特化的用例难以自证公允；
- 新增版本无需新增测试代码。

**两条前提：**共享用例必须支持版本参数注入、不得硬编码版本号，否则会退化成"每版本独有"；修改共享用例会影响该应用所有历史版本，须在 PR 中声明受影响的版本范围。

### 7.3 结果归档

结果按**应用版本 + openEuler 版本**双层归档，与每个 Dockerfile 一一对应。目标仓只归档双架构 JUnit 与 `version_info.json`；完整构建日志与聚合 `results.json` 只进入 candidate/artifact，避免仓库体积随构建次数增长。

> 该布局超出目标仓 README 当前定义的最小目录单元，批量产出前需与仓库 maintainer 确认。

### 7.4 meta.yml

`path` 为 **MDU 相对路径**（相对 `meta.yml` 所在目录），不带应用名前缀：

```yaml
5.0.2-oe2403sp1:
  path: 5.0.2/24.03-lts-sp1/Dockerfile
  arch: aarch64          # 可选；省略 = 双架构
```

解析器兼容存量数据中的仓库根相对路径与前导斜杠写法，但生成一律产出 MDU 相对路径。校验只针对本次变更的 MDU，范围外的存量问题记为 warning，不阻断本次变更。

---

## 8. 常见问题

### Q: 提了 Issue 但一直没有反应，怎么排查？

1. 标题是否以 `【自动升级需求】` 开头，后缀是 `add ...`（新增镜像）/ `upgrade <app> to ...`（应用升级）/ `upgrade openEuler to ...`（openEuler 升级）；旧标题 `【new-image】` / `【new-version】` / `【oe-upgrade】` 已下线，不再识别；
2. 所选场景对应的必填字段是否齐全（新增镜像至少要有软件包名称、源码仓库、所属领域；升级要有软件名、源码仓库、软件版本）；
3. 单次扫描默认最多认领 1 个新 Issue，高峰期可能排队；
4. 查看 **Watch auto-upgrade GitCode Issues** 工作流的运行日志。

### Q: 为什么不用 QEMU 做跨架构构建，而要准备两组 Runner？

跨架构模拟会掩盖架构差异——依赖在模拟层"能跑"不代表在原生 aarch64 上能跑，这会让双架构验证失去意义。因此构建必须在对应架构的原生 Runner 上执行。

### Q: 一个架构通过、另一个失败，会怎么处理？

整轮判定为未收敛。Fixer 拿到两份报告后做一次最小修复，产出下一轮候选重新验证。**双架构必须在同一个候选上同时通过**，不接受"分别通过过"。

### Q: 4 轮修复仍然失败会怎样？

流水线停止，标记为 `failure` 并保留全部构建、测试与修复证据。系统不会为了让流水线变绿而弱化测试。

### Q: Agent 会不会直接改到目标仓？

不会。生成与修复阶段的 Agent 没有仓库写能力，只能修改任务契约白名单内的候选文件；所有 Git 与平台写操作集中在验证完成后的交付阶段，由确定性代码执行。

### Q: 生成的 PR 会直接提到 openeuler 官方仓吗？

当前交付固定为测试模式：分支推送到配置的 fork 仓库，再向 `openeuler/openeuler-docker-images` 提**跨仓 PR**。生产直推模式（`direct_branch_pr`）虽已定义但尚未接入任何 workflow，需要显式开启并同时恢复重复 PR 守卫。

### Q: 测试用例怎么保证不是"假测试"？

三道防线：① Testcase QA 对抗复核，专门质疑弱断言；② 测试必须断言精确版本与真实功能路径，仅检查进程或端口存活不被接受；③ 就绪判定基于 `HEALTHCHECK` 或 120 秒容器行为观察，`EXPOSE` 端口不参与调度——脚本的真实功能断言才是结论依据。

### Q: 工具链版本会不会随时间漂移？

不会。hadolint / jq / opencode 的版本、下载地址与 SHA256 锁定在 [`.github/toolchain.lock.yml`](.github/toolchain.lock.yml)，Python 依赖锁定在 [`.github/python-phase1.lock.txt`](.github/python-phase1.lock.txt)，缓存于 Runner 的 `/opt/oe-image-tools`。场景二的 AI Agent 同样用这份锁定工具链里的 opencode。

### Q: CI 修复组件手动跑了但没有触发修复，怎么排查？

1. 目标仓 PR 是否确实带 `ci_failed` 标签（不是拼写变体）；
2. `config/watchlist.json` 中该仓库的 `enabled` 是否为 `true`；
3. PR 标题是否命中跳过规则（预发布版本或 `fix:` 前缀）；
4. `DISPATCH_TOKEN` / `GITCODE_TOKEN` 是否具备所需权限；
5. 查看 **Watch CI failed PRs** 的运行日志，搜索 `→ Skipping` 或 `❌`。

### Q: Fix PR 的 CI 又失败了怎么办？

手动再触发一次修复：对**原始 PR** 重新 dispatch，`ci-log-analysis` 会结合新的失败日志，AI 对 Fix PR 追加 commit 重试；同一 PR 累计 6 个 run 仍未通过则停止并提示人工介入。

### Q: CI 修复组件为什么要在容器里逐条执行，而不是直接改 Dockerfile？

文本层面的盲改无法证明改动真的能构建通过。在容器里逐条执行 `RUN` 并即时修复，跑通的命令序列才是"已被证明可行"的；再反推回 Dockerfile 并用 `docker build` 从零复验一次，确保反推没有引入偏差。

### Q: 想手动跳过某条 PR 怎么做？

移除该 PR 的 `ci_failed` 标签即可，下次手动扫描不再处理它。

### Q: 不想搭自托管机器，能直接跑在 GitHub 托管 Runner 上吗？

可以，手动触发 **Fix PR CI failures** 时把三个标签输入换成托管标签：轻量的用 `["ubuntu-latest"]`，amd64 修复用 `["ubuntu-latest"]`，arm64 修复/复验用 `["ubuntu-24.04-arm"]`（arm64 托管 Runner 目前**仅公开仓免费**）。三点注意：

1. **缓存退化**：托管 Runner 每次都是干净环境，工具链（hadolint / jq / opencode）会在每个 Job 重新下载；`/opt/oe-image-tools` 的跨 Job 缓存只有自托管 Runner 才有。
2. **6 小时/job 上限**：托管 Runner 超过即被砍；自托管没有这个限制。重型镜像（如源码编译的 milvus）整轮修复可能被砍在构建中途——那属于预算不足，不是修复失败。
3. **预装差异**：托管的 Ubuntu Runner 自带 Docker、buildx 与 `gh`；自托管机器需要自己装（`gh` 只在 GitHub 平台的 Fix PR 创建路径上用到）。

要把选择固定下来就设对应 Variables。

---

## 9. 目录结构

```text
openeuler-docker-images-workflow/
├── .github/
│   ├── actions/
│   │   ├── phase1-setup/                    # 工具链准备与 Runner 自检（各场景共用）
│   │   ├── phase1-replay/                   # 候选回放
│   │   └── phase1-emit-patch/               # 候选补丁产出
│   ├── agents/
│   │   ├── image-creator.md                 # ① 镜像生成者
│   │   ├── testcase-creator.md              # ①③④ 测试生成者
│   │   ├── testcase-qa.md                   # ①③④ 测试挑战者
│   │   ├── upgrade-creator.md               # ② 升级 Dockerfile 生成者
│   │   ├── upgrade-auditor.md               # ② 已是最新版本的审计者
│   │   ├── upgrade-fixer.md                 # ② 审计后修复者
│   │   ├── testgen-creator.md               # ④ KunpengTest 测试脚本生成者
│   │   ├── ci-failure-analyst.md            # CI 修复组件：失败诊断师
│   │   ├── dockerfile-builder.md            # CI 修复组件：容器构建修复工程师
│   │   └── code-fixer.md                    # ①③ 修复者（内置故障诊断）
│   ├── workflows/
│   │   ├── monitor_auto_upgrade_issues.yml  # 唯一 Issue 入口（【自动升级需求】三个场景统一认领）
│   │   ├── create_new_images.yml            # ① 主编排（prepare → 4 轮 → 交付）
│   │   ├── _create_new_image_rounds.yml     # ① 单轮验证-修复-决策组件
│   │   ├── upgrade_upstream_versions.yml    # ② 应用自动升级主编排（Issue 驱动 / 手动）
│   │   ├── _upgrade_app.yml                 # ② 单应用升级组件（prepare → x64/arm64 容器重放 → 双架构验证 → PR）
│   │   ├── monitor_ci_failed_prs.yml        # CI 修复组件：扫 ci_failed PR（仅手动）
│   │   ├── ci_fix_pipeline.yml              # CI 修复组件入口薄壳（手动 / repository_dispatch）
│   │   ├── _ci_repair.yml                   # CI 修复组件（prepare → 分析 → 3 轮修复 → 落回）
│   │   ├── _ci_fix_round.yml                # CI 修复组件：单轮修复（arm64 首修 → amd64 → arm64 复验）
│   │   ├── dispatch_oe_upgrade_tasks.yml    # ③ 独立手动派发器（按任务列表直接派发 worker）
│   │   ├── schedule_oe_upgrade_tasks.yml    # ③ 手动备用派发入口（GitHub schedule 已移除）
│   │   ├── monitor_oe_upgrade_issues.yml    # ③ 旧活动控制器（保留，不再自动调度）
│   │   ├── oe_upgrade_worker.yml            # ③ 单任务 worker（prepare → 4 轮 → 封存 → PR → 收口）
│   │   ├── runner_disk_guard.yml            # Runner 磁盘巡检与清理（每台主 Runner 一个 Job）
│   │   ├── issue_contract_test.yml          # GitCode Issue API 契约冒烟
│   │   └── test-e2e.yml                     # 开发自测（不创建真实 PR）
│   ├── toolchain.lock.yml                   # 工具链版本 + SHA256 锁
│   └── python-phase1.lock.txt               # Python 依赖锁
├── config/
│   ├── watchlist.json                       # CI 修复组件的仓库列表与扫描参数（仅手动使用）
│   └── upgrade-apps.yml                     # ② 场景二软件清单（人工维护，不遍历目标仓）
├── deploy/
│   ├── auto-upgrade-issue-poll/             # 轮询机上的 5 分钟统一 Issue 监控 timer 与安装脚本
│   ├── oe-upgrade-dispatch/                 # 轮询机上的场景三 5 分钟定时派发 timer 与安装脚本
│   └── runner-disk-guard/                   # 轮询机上的 30 分钟磁盘巡检 timer 与安装脚本
├── scripts/
│   ├── harness/
│   │   ├── flow.py                          # 阶段一确定性编排入口
│   │   ├── run.py                           # legacy Agent/测试入口
│   │   ├── parse_issue.py                   # Issue 解析与领域映射
│   │   ├── query_version.py                 # 上游 / oe 版本对比查询
│   │   ├── validate_meta.py                 # meta.yml schema 校验
│   │   ├── gate_diff.py                     # "只能新增"差分门禁
│   │   ├── compose_pr.py                    # PR 内容组装
│   │   ├── upgrade_scan.py                  # ② 版本发现（清单版本 vs 目标仓 → 升级矩阵）
│   │   ├── upgrade_apply.py                 # ② 单应用升级（补测试 + AI 生成 Dockerfile + 推分支）
│   │   ├── upgrade_open_pr.py               # ② 升级 PR 正文与跨仓 PR
│   │   ├── testgen_scan.py                  # ② 指定应用解析
│   │   └── testgen_generate.py              # ② 测试脚本生成与静态校验
│   ├── stages/                              # CI 修复组件阶段脚本：ci-log-analysis / build-fix / code-fix
│   ├── watch/                               # CI 修复组件：PR 轮询与入口解析
│   ├── lib/                                 # 见下节模块说明
│   ├── utils/scoring.py                     # 置信度计算
│   ├── bootstrap_tools.py                   # 工具链落地
│   └── runner_preflight.py                  # Runner 能力自检
├── docs/
│   ├── issue-guide.md                       # 三个场景的 Issue 提交指南（标题 + 正文 + 示例）
│   └── runbooks/                            # 运维手册
# 知识库（app-notes / failure-patterns）已移出本仓：
# https://github.com/cosdt/openeuler-docker-images-KonwledgeBase
├── templates/
│   └── pr.md                                # PR 模板
├── tests/                                   # 本仓单元、契约与工作流回归测试
├── requirements.txt                         # 运行时依赖（requests）
├── DESIGN.md                                # 系统设计与关键决策
└── REQUIREMENTS.md                          # 项目目标与约束
```

> ① = 场景一（新增镜像）　② = 场景二（应用自动升级）　③ = 场景三（openEuler 版本升级）　其余为共享能力（CI 修复组件为手动入口）

---

## 10. 模块说明

### 10.1 编排与门禁

| 模块 | 职责 |
|------|------|
| [`scripts/harness/flow.py`](scripts/harness/flow.py) | 阶段一全部确定性子命令：prepare、replay、package、release、fork-deliver、issue 生命周期 |
| [`scripts/lib/task_spec.py`](scripts/lib/task_spec.py) | 场景无关的任务契约：应用、版本、源码引用、目标路径与允许变更范围 |
| [`scripts/lib/target_contract.py`](scripts/lib/target_contract.py) | 候选目录的确定性门禁：目录边界、必需文件、命名规范 |
| [`scripts/harness/gate_diff.py`](scripts/harness/gate_diff.py) | "只能新增"差分检查 |
| [`scripts/lib/candidate_bundle.py`](scripts/lib/candidate_bundle.py) | 不可变候选包的封存与校验 |

### 10.2 生成与对抗

| 模块 | 职责 |
|------|------|
| [`scripts/lib/generation_pipeline.py`](scripts/lib/generation_pipeline.py) | Creator / QA 生成期流水线与轮次控制 |
| [`scripts/lib/agent_runtime.py`](scripts/lib/agent_runtime.py) | Agent 进程管理与结构化输出契约 |
| [`scripts/lib/ai_provider.py`](scripts/lib/ai_provider.py) | 所有场景统一的模型、provider、baseURL、API Key 与超时配置 |
| [`scripts/lib/evidence_resolver.py`](scripts/lib/evidence_resolver.py) | Harness 受限取证——Agent 声称的证据由 Harness 固定，不由 Agent 自证 |
| [`scripts/lib/upstream_format_check.py`](scripts/lib/upstream_format_check.py) | 上游引用格式校验 |

### 10.3 验证与修复

| 模块 | 职责 |
|------|------|
| [`scripts/lib/native_validation.py`](scripts/lib/native_validation.py) | 原生构建、健康驱动的就绪调度、功能测试执行 |
| [`scripts/lib/native_repair.py`](scripts/lib/native_repair.py) | Fixer 收敛循环与轮次预算 |
| [`scripts/lib/failure_classification.py`](scripts/lib/failure_classification.py) | 失败分类，决定是否可修复以及交给谁修 |
| [`scripts/lib/failure_knowledge.py`](scripts/lib/failure_knowledge.py) | verified 结构化故障知识库读写 |
| [`scripts/lib/result_aggregation.py`](scripts/lib/result_aggregation.py) | 双架构结果聚合与轮次裁决 |

### 10.4 平台与交付

| 模块 | 职责 |
|------|------|
| [`scripts/lib/gitcode_client.py`](scripts/lib/gitcode_client.py) | GitCode API 封装与 `DeliveryConfig`（环境 / 交付模式 / 推送去向） |
| [`scripts/lib/pr_delivery.py`](scripts/lib/pr_delivery.py) | 已验证候选的交付：分支推送、PR 创建、去重守卫 |
| [`scripts/lib/issue_lifecycle.py`](scripts/lib/issue_lifecycle.py) | Issue 认领、结果回写、失败终止处理 |
| [`scripts/lib/issue_router.py`](scripts/lib/issue_router.py) | Issue 标题 → 场景路由（`【自动升级需求】` + `add` / `upgrade` / `upgrade openEuler` 后缀；旧 `【new-image】` / `【new-version】` / `【oe-upgrade】` 已下线） |
| [`scripts/lib/git_workspace.py`](scripts/lib/git_workspace.py) | 目标仓克隆与工作区隔离 |
| [`scripts/lib/toolchain.py`](scripts/lib/toolchain.py) | 锁文件驱动的工具链解析与校验 |

### 10.5 场景二：应用自动升级

| 模块 | 职责 |
|------|------|
| [`scripts/lib/upstream_evidence.py`](scripts/lib/upstream_evidence.py) | 证据适配与提示词渲染：把 Issue 上游证据归一化为 `source=gitcode-issue`（保留 L1 证据、`l3_evidence`、`install_candidates`），也支持手动 `source=manual` 证据，生成 AI 提示词片段；PR 正文不再展开证据 |
| [`scripts/lib/app_notes.py`](scripts/lib/app_notes.py) | 应用注意点：读取 `<KB_DIR>/app-notes/<app>.md` 注入提示与构建预算；把 Agent 返回的 `app_note` 合并为按版本隔离的「自动沉淀」章节，保留人工内容 |
| [`scripts/harness/publish_app_note.py`](scripts/harness/publish_app_note.py) | 把 Agent 总结的 app note 推到 `auto/app-note/<app>` 分支并向本仓开独立 notes PR |
| [`scripts/harness/upgrade_scan.py`](scripts/harness/upgrade_scan.py) | 版本发现：Issue 证据 / 清单手动 `version` / `source_url` × 目标仓已有版本 → 升级矩阵 + 目标版本已存在的审计矩阵 |
| [`scripts/harness/upgrade_audit.py`](scripts/harness/upgrade_audit.py) | 目标版本已存在的审计与修复：确定性检查版本/tag/meta/测试脚本/image-info，AI 审计后调修复 Agent，更新 Dockerfile 与 doc/image-info.yml，推修复分支，双架构原生校验通过后开 PR |
| [`scripts/lib/version_upgrade.py`](scripts/lib/version_upgrade.py) | 确定性落盘：复制版本目录、写入 AI 生成的 Dockerfile、更新 README/doc 版本号、追加 `meta.yml`；生成内容不符合目标版本即失败并清理 |
| [`scripts/harness/upgrade_apply.py`](scripts/harness/upgrade_apply.py) | 单应用升级：切分支、AI 依 Issue 证据 / 清单版本与上游源码生成 Dockerfile、缺测试则补、确定性落盘、commit、推送，并产出 `task-spec.json` |
| [`scripts/harness/upgrade_open_pr.py`](scripts/harness/upgrade_open_pr.py) | 升级 PR 正文（统一表格版式：概览 / 变更 / 验证 + 本次运行链接）与跨仓 PR 创建 |

### 10.6 场景三：openEuler 版本升级

| 模块 | 职责 |
|------|------|
| [`scripts/lib/oe_upgrade_contract.py`](scripts/lib/oe_upgrade_contract.py) | Issue 请求契约：解析标题与正文（目标版本必须与标题一致，`Scope` 取领域列表）、生成固定 `UpgradeRequest` 与 `request_key` |
| [`scripts/lib/oe_upgrade_planner.py`](scripts/lib/oe_upgrade_planner.py) | 确定性规划：按 Scope 扫描目标仓 MDU，对比已有版本，产出任务清单、规划失败与告警 |
| [`scripts/lib/oe_upgrade_dispatcher.py`](scripts/lib/oe_upgrade_dispatcher.py) | 独立手动派发：根据固定任务列表、已有 PR、worker 运行与失败标记选择待处理任务，直接派发 worker，不写 Issue 评论 |
| [`scripts/lib/oe_upgrade_controller.py`](scripts/lib/oe_upgrade_controller.py) | 旧版一次性控制器：写入活动汇总评论、核对 worker 运行、按顺序派发任务、收口活动（保留兼容） |
| [`scripts/lib/oe_upgrade_advance.py`](scripts/lib/oe_upgrade_advance.py) | 纯状态投影：根据目标仓目录状态、已有 PR、worker 运行与失败标记判断下一步（等待 / 派发 / 完结） |
| [`scripts/lib/oe_upgrade_candidate.py`](scripts/lib/oe_upgrade_candidate.py) | 确定性派生候选：复制既有版本目录、生成目标 oe 目录与 `meta.yml` 追加 |
| [`scripts/lib/oe_upgrade_test_prep.py`](scripts/lib/oe_upgrade_test_prep.py) | 场景三测试准备：校验并复用存量 `tests/test.sh`，不生成测试；缺失时跳过测试，契约不通过时失败 |
| [`scripts/lib/oe_upgrade_sanitizer.py`](scripts/lib/oe_upgrade_sanitizer.py) | Agent 改动的检查点与白名单清洗 |
| [`scripts/lib/oe_upgrade_activity.py`](scripts/lib/oe_upgrade_activity.py) | 活动评论标记、请求评论解析、成功/失败/汇总评论渲染 |

### 10.7 CI 修复组件（手动，独立子系统）

CI 修复组件自带一套平台与 AI 调用层（`ci_*` 与 `ai_runner` / `opencode_run`），与场景一的 `gitcode_client.py` / `agent_runtime.py` 并存且互不依赖——它面向的是"修复别人仓库里已有的 PR"，与场景一的生成交付链路没有共享状态。

| 模块 | 职责 |
|------|------|
| [`scripts/watch/process_pr_events.py`](scripts/watch/process_pr_events.py) | 手动扫描：PR 状态、Fix PR 决策、跳过规则与 dispatch（含 attempt 计数） |
| [`scripts/watch/resolve_pr.py`](scripts/watch/resolve_pr.py) | 入口解析（prepare）：两种入口统一成一份 PR 元数据并写入 `$GITHUB_OUTPUT` |
| [`scripts/stages/ci-log-analysis.py`](scripts/stages/ci-log-analysis.py) | 阶段 1：取 PR diff + 失败日志 + 知识库 → AI 诊断报告 → 写入 `ci-fix-log` |
| [`scripts/stages/build-fix.py`](scripts/stages/build-fix.py) | 阶段 2/3：容器内逐条执行与修复、反推 Dockerfile、arm64 复验 |
| [`scripts/stages/code-fix.py`](scripts/stages/code-fix.py) | 阶段 4：最终 Dockerfile 落回源码树 |
| [`scripts/lib/ci_api.py`](scripts/lib/ci_api.py) | 平台工厂：按仓库 URL 在 GitCode / GitHub 实现间分发 |
| [`scripts/lib/ci_gitcode_api.py`](scripts/lib/ci_gitcode_api.py) | GitCode v5 PR 读写 + v4 Pipeline / Jenkins 日志抓取（逐行解析、编排层过滤、架构评分） |
| [`scripts/lib/ci_github_api.py`](scripts/lib/ci_github_api.py) | GitHub REST API（PR 读写） |
| [`scripts/lib/ci_data.py`](scripts/lib/ci_data.py) | `ci-fix-log` / `main` 分支文件读写（GitHub Contents API）与知识库追加 |
| [`scripts/lib/build_runner.py`](scripts/lib/build_runner.py) | Dockerfile 解析 / 定位 / diff 纯逻辑 + docker CLI 封装（容器清理、`docker build`） |
| [`scripts/lib/fix_pr_body.py`](scripts/lib/fix_pr_body.py) | Fix PR 标题（软件名 + 版本）与正文生成 |
| [`scripts/lib/ai_runner.py`](scripts/lib/ai_runner.py) | Agent 统一入口：按 `AI_RUNNER` 分发 opencode / claude-code |
| [`scripts/lib/opencode_run.py`](scripts/lib/opencode_run.py) / [`claude_code_run.py`](scripts/lib/claude_code_run.py) | 两个 AI 后端的调用封装（实时日志转发、超时进程组清理） |
| [`scripts/lib/stage_common.py`](scripts/lib/stage_common.py) | 阶段公共工具：Agent 提示词定位、规范文件发现、仓库标识归一、阶段日志 |
| [`scripts/lib/discover_conventions.py`](scripts/lib/discover_conventions.py) | 读取源仓库规范文件并注入 Agent 提示 |

---

## 11. 延伸阅读

| 文档 | 内容 |
|------|------|
| [`docs/issue-guide.md`](docs/issue-guide.md) | 三个场景的 Issue 提交指南：标题规则、正文字段、完整示例与常见拒绝原因 |
| [`REQUIREMENTS.md`](REQUIREMENTS.md) | 项目目标、部署约束、测试策略结论及其论证 |
| [`DESIGN.md`](DESIGN.md) | 系统设计全文：仓库规范、工作流、Agent 协作、构建流水线、命名规范、风险与缓解 |
| [`failure-patterns/README.md`](https://github.com/cosdt/openeuler-docker-images-KonwledgeBase/blob/main/failure-patterns/README.md) | 场景一 / 三 故障知识库的组织与维护策略（独立知识库仓） |
| [`failure-patterns/ci-failure-patterns.md`](https://github.com/cosdt/openeuler-docker-images-KonwledgeBase/blob/main/failure-patterns/ci-failure-patterns.md) | CI 修复组件的失败模式知识库（按模式分类，修复通过 CI 后追加） |
| [`docs/runbooks/`](docs/runbooks/) | 运维手册 |
| [openeuler-docker-images](https://gitcode.com/openeuler/openeuler-docker-images) | 目标仓库与其现行规范 |
| [easysoftware-autoupgrade](https://github.com/opensourceways/easysoftware-autoupgrade) | 社区已有的镜像升级系统；场景二取代其升级链路（版本与上游证据改由 `【自动升级需求】` Issue 提供） |
| [docker-images-workflow](https://github.com/FdeCad/docker-images-workflow) | CI 修复组件的来源仓库：CI 失败自动修复流水线（容器内逐条修复、arm64 复验、Fix PR 自管理） |
