# Issue 提交指南（新增镜像 / 应用升级 / openEuler 升级）

面向需要向 [openeuler-docker-images](https://gitcode.com/openeuler/openeuler-docker-images) 提需求的社区用户。三个场景的 Issue 格式都写在本文件，按场景照抄即可，不需要接触流水线仓库。

入口：GitCode → `openeuler/openeuler-docker-images` → Issues → 新建 Issue。

---

## 1. 三个场景怎么选

| 你的诉求 | 场景 | 标题后缀 |
|---|---|---|
| 仓库里还没有这个软件的镜像，想新增 | ① 新增镜像 | `add <软件包> <应用版本> docker image on openEuler <openEuler版本>` |
| 已有镜像要升级到上游新版本（docker 镜像和/或 conda 包） | ② 应用版本升级 | `upgrade <软件名> to <目标版本> on openEuler <openEuler版本>` |
| openEuler 发布了新版本，存量应用要补齐新版本镜像 | ③ openEuler 版本升级 | `upgrade openEuler to <目标版本>` |
| 只想改 Dockerfile 里的构建参数，不升级版本 | 不提 Issue | 直接提 PR 或联系维护者 |

三个场景的标题**统一以 `【自动升级需求】` 开头**，后面用不同后缀区分。

---

## 2. 标题规则

### 2.1 三种标题

```text
① 【自动升级需求】add <软件包> <应用版本> docker image on openEuler <openEuler版本>
② 【自动升级需求】upgrade <软件名> to <目标版本> on openEuler <openEuler版本>
③ 【自动升级需求】upgrade openEuler to <目标版本>
```

示例：

```text
① 【自动升级需求】add kvrocks 2.16.0 docker image on openEuler 24.03-LTS-SP4
② 【自动升级需求】upgrade grpc to 1.85.4 on openEuler 24.03-lts-sp4
③ 【自动升级需求】upgrade openEuler to 24.03-LTS-SP4
```

### 2.2 通用注意

- 前缀 `【自动升级需求】` 必须原样保留（中文方括号）；
- `add` / `upgrade` / `to` / `on openEuler` 是固定英文关键字，前后各一个空格；
- 标题里不要加“请”“麻烦”“版本升级”等额外文字；
- 软件名只能是目标仓里的目录名/包名，不要写中文、空格或产品宣传名；
- 版本号不要带空格或斜杠，例：`1.85.4`、`2.16.0`；
- openEuler 版本 `24.03-lts-sp4`、`24.03-LTS-SP4` 均可，大小写不敏感。

### 2.3 旧标题已下线

`【new-image】` / `【new-version】` / `【oe-upgrade】` 三种旧标题**不再支持**，对应旧监控工作流已移除；沿用旧标题提交的 Issue 会被识别为无效并回帖说明。请统一使用第 2.1 节的三种标题。

---

## 3. 场景一：新增镜像

### 3.1 标题

```text
【自动升级需求】add <软件包> <应用版本> docker image on openEuler <openEuler版本>
```

例如：

```text
【自动升级需求】add kvrocks 2.16.0 docker image on openEuler 24.03-LTS-SP4
```

### 3.2 正文（必填三个字段）

```markdown
**软件包名称（Package Name）：** kvrocks
**源码仓库（Source Repository）：** https://github.com/apache/kvrocks/tree/v2.16.0
**所属领域（Domain）：** 数据库
```

- **软件包名称**：发布后的镜像名，也是目标仓目录名，必须与标题里的软件包一致；
- **源码仓库**：必须是 `https://`，建议指向**具体 tag 或 release**，避免生成过程中上游漂移；
- **所属领域**：决定目标目录，中英文均可识别。

领域 → 目标目录映射：

| 领域关键词 | 目标目录 |
|---|---|
| 人工智能、AI、机器学习、ML | `AI/` |
| 大数据、bigdata | `Bigdata/` |
| 数据库、db、database | `Database/` |
| 云计算、云原生、虚拟化、网络、cloud | `Cloud/` |
| 高性能计算、HPC | `HPC/` |
| 存储、storage | `Storage/` |
| distroless | `Distroless/` |
| 其他、others | `Others/` |

### 3.3 提交后会发生什么

1. 监控工作流扫描到后认领，并回写 Issue 状态；
2. 生成 Dockerfile、`meta.yml`、README、`doc/image-info.yml` 与 `tests/test.sh`；
3. 门禁 + x86_64 / aarch64 双架构原生构建与功能测试，失败自动修复（有界轮次）；
4. 通过后提交 PR 并回复链接；无法收敛时附带诊断证据交维护者判断。

---

## 4. 场景二：应用版本升级

自动升级覆盖两个目标仓，**同一个 Issue 会自动判断升级哪里**：

- `openeuler/openeuler-docker-images`：生成/更新 Dockerfile，双架构构建 + 功能测试，提 PR；
- `openeuler/conda-ecopkgs`：在 `packages/<包名>/supported-versions.yml` 登记新版本，提 PR。

两个仓都有该软件时两边都会执行；只有一边有就只执行那一边。

### 4.1 标题

```text
【自动升级需求】upgrade <软件名> to <目标版本> on openEuler <openEuler版本>
```

示例：

```text
【自动升级需求】upgrade grpc to 1.85.4 on openEuler 24.03-lts-sp4
【自动升级需求】upgrade benchmark to 1.11.0 on openEuler 24.03-LTS-SP4
```

### 4.2 正文（上游证据）

参数全部写在标题里，正文只填上游证据。推荐直接用 Issue 模板生成的两列表格（`字段` / `值`），可选字段留空写 `（空）`：

```text
| 字段 | 值 |
| :--- | :--- |
| **软件名** | grpc |
| **源码仓库** | https://github.com/grpc/grpc |
| **软件版本** | 1.85.4 |
| **上游支持检查点** | kp.l1.arm_ci |
| **上游支持检查点地址** | https://ci.example.com/jobs/1 |
| **门禁路径** | .github/workflows/ci.yml |
| **门禁地址** | https://github.com/grpc/grpc/blob/<sha>/.github/workflows/ci.yml |
| **门禁运行地址** | https://github.com/grpc/grpc/actions/runs/1 |
| **测试深度** | smoke |
| **中游检查点** | kp.l3.openeuler_image |
| **中游制品** | 1.85.4-oe2403sp4 |
| **中游路径** | https://gitcode.com/openeuler/openeuler-docker-images/tree/master/Others/grpc |
| **安装候选** | source |
| **候选包地址** | https://github.com/grpc/grpc/archive/v1.85.4.tar.gz |
| **候选包制品** | grpc-1.85.4.tar.gz |
```

平铺行格式仍兼容：每行一个字段，字段名与值之间是半角冒号加一个空格（`: `）：

```text
软件名: grpc
源码仓库: https://github.com/grpc/grpc
软件版本: 1.85.4
上游支持检查点: kp.l1.arm_ci
上游支持检查点地址: https://ci.example.com/jobs/1
门禁路径: .github/workflows/ci.yml
门禁地址: https://github.com/grpc/grpc/blob/<sha>/.github/workflows/ci.yml
门禁运行地址: https://github.com/grpc/grpc/actions/runs/1
测试深度: smoke
中游检查点: kp.l3.openeuler_image
中游制品: 1.85.4-oe2403sp4
中游路径: https://gitcode.com/openeuler/openeuler-docker-images/tree/master/Others/grpc
安装候选: source
候选包地址: https://github.com/grpc/grpc/archive/v1.85.4.tar.gz
候选包制品: grpc-1.85.4.tar.gz
```

说明：

- `软件名` / `软件版本` 必须与标题一致（版本允许 `v` 前缀）；
- `上游支持检查点`、`中游检查点`、`安装候选` 三组都可以整组删掉，表格里留 `（空）` 等价于未填；
- `门禁路径` / `安装候选` 可以重复多组，每组连续若干行，合成列表项；
- `中游检查点` 一组只在 docker 仓库已有该版本镜像时填写，有镜像时优先参考它；
- 旧的 JSON 证据块仍可识别，但不再推荐；括号里的英文（如 `software.name`）是旧 JSON 字段名，只作对照，**实际填写时不要写括号**。

字段约束：

| 字段 | 必填 | 说明 |
|---|---|---|
| `软件名`（`software.name`） | 是 | 必须与标题里的软件名一致 |
| `源码仓库`（`software.repo_url`） | 是 | 必须是 `https://` |
| `软件版本`（`software.version`） | 是 | 必须与标题版本一致（允许 `v` 前缀） |
| `上游支持检查点` / `上游支持检查点地址` | 否 | 对应 `upstream_evidence.evidence.check_id` / `source_url` |
| `门禁路径` / `门禁地址` / `门禁运行地址` / `测试深度` | 否 | 对应 `upstream_evidence.evidence.ci_workflows[]` 的一项 |
| `中游检查点` / `中游制品` / `中游路径` | 否 | 对应 `l3_evidence`；有 docker 镜像时优先 |
| `安装候选` / `候选包地址` / `候选包制品` | 否 | 对应 `install_candidates`（`source` / `binary`）；最终是否二进制直装由升级 Agent 根据实际 Dockerfile 决定 |

### 4.3 提交后会发生什么

- **docker 升级**：缺目标版本目录时补 `tests/test.sh` + AI 依证据生成 Dockerfile + 元数据落盘 + 双架构原生验证，通过后开 PR；目标版本目录已存在时不跳过，AI 审计后由修复 Agent 更新 Dockerfile 与 `doc/image-info.yml`，同样先过双架构校验再开 PR；
- **conda 登记**：按该包 `package.yml` 的 `channel` 查询 anaconda.org，目标版本缺对应架构产物时跳过登记与建 PR，并在运行日志记录原因；缺 `tests/cases.yml` 时自动补一份通用用例；
- **两库都没有该软件**：如果它不在软件清单里，会自动分类领域并调用场景一 `create_new_images.yml` 新建镜像；等待场景一新建成功后把该软件写入本仓 `config/upgrade-apps.yml`（docker 目标，存在同名 conda 包时一并写 conda 目标），之后即可正常升级；场景一失败或超时则会挂起并附失败摘要；
- **app-notes PR**：Agent 会把本次构建经验写入 `config/app-notes/<app>.md` 并单独开一个 notes PR，评审合并与否不影响本次升级。

---

## 5. 场景三：openEuler 版本升级

### 5.1 标题

```text
【自动升级需求】upgrade openEuler to <目标版本>
```

例如：

```text
【自动升级需求】upgrade openEuler to 24.03-LTS-SP4
```

### 5.2 正文（目标版本与作用域）

```markdown
| 字段 | 值 |
| :--- | :--- |
| **openEuler 目标版本** | 24.03-lts-sp4 |
| **领域** | HPC |
```

- 正文也兼容旧的平铺写法：`openEuler 目标版本（Target openEuler Version）` 与 `Scope`；
- 目标版本与标题里的版本必须一致，否则 Issue 被拒绝并回帖原因；
- `领域`（旧字段 `Scope`）只接受 `AI` / `Bigdata` / `Cloud` / `Database` / `HPC` / `Others` / `Storage`，多个领域用逗号分隔，留空或 `all` 表示全部。

### 5.3 提交后会发生什么

扫描器识别并认领场景三 Issue 后只回评「已认领」，不会自动派发任务；需要维护者手动触发独立派发器 `dispatch_oe_upgrade_tasks.yml`。派发器按 Issue 固化 `request_key`，为本批任务固定 `base_sha`（可用仓库变量 `OE_UPGRADE_BASE_SHA` 固定多批基线），按 Scope 扫描目标仓生成固定任务清单；每次可按 `dispatch_limit` 并行派发多个任务（首次可用默认 `6`，后续由 hwy2 上的 `oe-upgrade-dispatch.timer` 维持 8 个并发 worker（缺几个补几个），每个软件一个独立 worker run，每个任务完成 prepare → 双架构容器重放 → 4 轮双架构校验 → 封存 → PR；worker 无论成功还是失败都回写跟踪 Issue，成功 PR 会关联跟踪 Issue。

---

## 6. 状态说明

流水线**不再修改 Issue 状态或手动关闭 Issue**，而是通过回写评论记录处理进展；PR 创建时会关联来源 Issue，PR 合入后由 GitCode 自动关闭 Issue。

| 回写评论 | 含义 | 你需要做什么 |
|---|---|---|
| 已接纳 / 已启动 | 流水线已触发 | 可点评论里的运行链接看进度 |
| 已生成 PR | PR 已创建并关联 Issue，等待评审 | 去评审 PR，合入后 Issue 自动关闭 |
| 已完成 | 本轮已处理完成 | 无需操作；如需关单请以关联 PR 合入为准 |
| 未完成 / 需要人工处理 | 自动流程失败或需要人工判断 | 看评论里的失败摘要和运行链接，修正后重新提交 Issue |
| 自动处理未启动 | 标题/正文不满足格式或字段不合法 | 按评论原因修正后重新提交 |
| 自动处理待维护者确认 | 普通用户需求等待人工审批 | 维护者评论 `/autopilot approve <request_id>` 或 `/autopilot reject <request_id> <原因>` |
| 自动处理需要补充信息 | 识别缺少字段或存在歧义 | 修改 Issue 正文补充信息（第一版暂不解析评论里的自然语言） |
| 检测到重复需求 | 同一需求已有活跃任务，本次未派发 | 到评论里关联的 Issue 跟进即可 |

同一个软件已有进行中的 Issue 时，新 Issue 会在扫描时排队，等前一个完成后再被自动接纳。

---

## 7. 自然语言新建 Issue 与人工确认

除上面的固定模板外，第一版支持直接**新建 Issue 用自然语言**描述需求（Issue 评论暂不解析自然语言，仅支持审批指令）：

```text
帮我把 istio 升级到 1.32.2，用 openEuler 24.03 LTS SP4
```

```text
新建一个 kvrocks 2.16.0 镜像，源码 https://github.com/apache/kvrocks/tree/v2.16.0，领域 Database
```

```text
把 openEuler 镜像升级到 24.03 LTS SP4，只做 HPC
```

- **旧固定模板继续兼容**，无需迁移。
- **白名单用户**（`config/intake-whitelist.yml`，默认包含 bot）的 Issue 识别通过后自动认领并派发。
- **普通用户**的 Issue 识别后不会立即派发，公共层会回写一条“自动处理待维护者确认”评论，包含识别结果、`request_id` 和路由信息。
- **维护者确认**：由 GitCode 仓库 maintainer/owner 或 `config/intake-approvers.yml` 中的审批人在 Issue 评论中发送固定指令：
  - 确认执行：`/autopilot approve <request_id>`
  - 拒绝执行：`/autopilot reject <request_id> <原因>`
  - 重新识别：`/autopilot recheck <request_id>`
- 非审批人指令、提交者自审、过期 `request_id` 的指令会被忽略；Issue 正文修改后需重新识别并生成新的 `request_id`。
- 信息不足或被拒绝时 Issue 保持打开，公共层评论说明缺失字段或原因；用户可修改正文等待下一轮扫描重新识别，或关闭后重新提交。
- 自然语言识别的模型配置与场景 Agent 一致，复用仓库统一的 `AI_MODEL` / `AI_PROVIDER_ID` / `OPENAI_BASE_URL` / `AI_API_KEY`。
- **触发方式（当前仍运行旧监控）**：生产链路继续由 hwy2 上的 `auto-upgrade-issue-poll.timer` 每 **5 分钟**派发 `monitor_auto_upgrade_issues.yml`，工作流调用旧 `flow.py issue-dispatch`，只处理固定模板 Issue。新的自然语言 `issue-intake`（白名单/审批/ClaimStore/Agent）已保留在代码库中，待后续测试确认后再切换接入自动监控。临时手动触发旧 Issue 扫描：
  ```bash
  gh workflow run monitor_auto_upgrade_issues.yml \
    --repo cosdt/openeuler-docker-autopilot \
    -f max_issues=3
  ```

---

## 8. 常见拒绝原因

| 回帖原因 | 修正方式 |
|---|---|
| `title must match 【自动升级需求】add ...` | 严格按第 3.1 节格式重写标题 |
| `title must match 【自动升级需求】upgrade ...` | 严格按第 4.1 节格式重写标题 |
| `title must match 【自动升级需求】upgrade openEuler to ...` | 严格按第 5.1 节格式重写标题（旧 `【oe-upgrade】` 不再支持） |
| `invalid app name in title` | 软件名只能包含字母、数字、`.`、`_`、`-`，且以字母或数字开头 |
| `invalid version in title` | 版本号不要带空格/斜杠，例：`1.85.4` |
| `missing required field: ...` / `missing required fields: ...` | 补齐第 3.2 / 4.2 节标为必填的字段 |
| `body must contain the upstream evidence JSON object` | 正文按第 4.2 节补上平铺证据字段，每行 `字段: 值` |
| `software.name must match the app in the title` | `软件名` 与标题里的软件名保持一致 |
| `software.version must match the version in the title` | `软件版本` 与标题里的版本保持一致 |
| `software.repo_url must be an HTTPS URL` | 上游地址改成 `https://...` |
| `install_candidates` 相关报错 | 若填写，`type` 只能是 `source` / `binary`，`url` 必须是 HTTPS |
| `body: Target openEuler Version is required` | 场景三正文补上 `**openEuler 目标版本（Target openEuler Version）：**` |
| `title and body openEuler versions do not match` | 场景三标题与正文的 openEuler 版本改成一致 |
| `scope: unsupported domain ...` | `Scope` 只能填第 5.2 节列出的领域 |

---

## 9. FAQ

**Q：版本号写错了能改吗？**
A：Issue 还在「新建」时可以直接编辑；已「已接纳」后请等本次结束，再重新提一个正确的 Issue。

**Q：会同时升级 docker 和 conda 吗？**
A：该软件在两个仓都存在时都会升级；只有一边存在时只升级那一边。

**Q：conda 登记到哪个 openEuler 段？**
A：优先用标题里的 openEuler 版本；该段不存在时会新建。架构沿用该包最近一条版本记录（如 `noarch`、`x86_64/aarch64`）。

**Q：多久能看到结果？**
A：取决于排队和构建时长。docker 升级包含双架构构建与功能测试，通常比 conda 登记慢。

**Q：失败了怎么办？**
A：看「已挂起」回帖里的运行链接和失败摘要；修好上游/版本信息后重新提 Issue。需要人工介入时会保留完整证据。

**Q：提了 Issue 但一直没有反应，怎么排查？**
A：① 标题是否以 `【自动升级需求】` 开头且后缀正确；② 必填字段是否齐全；③ 单次扫描默认最多认领 1 个新 Issue，高峰期可能排队；④ 查看 **Watch 【自动升级需求】 GitCode Issues** 工作流的运行日志。

**Q：我可以直接提 PR 吗？**
A：可以。自动流程只是把「生成 + 验证 + 提 PR」串起来；人工 PR 同样欢迎。
