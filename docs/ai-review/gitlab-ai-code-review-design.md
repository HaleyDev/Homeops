# GitLab AI Code Review 实现设计

> 文档状态：设计方案，尚未实施  
> 范围：GitLab CI Job 产生原生 Job Hook 时，HomeOps 按受信任的 Job 映射只执行一个 ReviewSkill，由 Celery Worker 调用 Claude Agent SDK、校验结果并回写评论、门禁结果和 Commit Status。  
> 前置能力：[Claude Code / Agent SDK 接入设计](./claude-code-agent-sdk-design.md)  
> 关联能力：[GitLab AI 单元测试生成实现设计](./gitlab-ai-unit-test-generation-design.md)

## 1. 背景与最终建议

目标是把 AI Review 作为 GitLab 合并门禁的一部分，同时保持每次任务边界清晰、结果可定位、过程可审计。CI 负责 Review 任务的编排和门禁，HomeOps 不在内部串联多个业务阶段。

第一阶段采用以下决策：

1. **以 GitLab 原生 Job Hook 为 Review 触发入口**，CI Job 决定何时需要哪种 Review；
2. HomeOps 根据项目启用状态和受信任的 CI Job 名称映射到一个 `ReviewSkill`，不接受 Webhook 任意指定 Prompt 或 Skill；
3. 每次 Job Hook 最多创建一个 Skill Run，Worker 完成后不触发其他 ReviewSkill；
4. 同一 MR、同一 head SHA 可以分别运行基础语法、功能总结、功能正确性和安全审查，幂等键必须包含 `skill_key`；
5. 每次运行仍审查当前 MR 的有效全量 diff，而不是只看最后一个 commit；
6. 阻塞型 Skill 默认在 `build_status=running` 时触发，CI Job 查询门禁结果并以退出码决定是否放行；
7. 功能总结等信息型 Skill 不阻塞合并，基础语法、功能正确性和安全策略可以配置为阻塞；
8. Review Worker 只读代码，不修改、不提交、不推送任何文件；
9. 所有外部回写都必须以最新 SHA 校验和问题指纹去重为前提。

这种实现把“何时执行、执行哪个任务、是否阻塞”留在 CI，把“单次 Agent 执行、结果校验、幂等、评论和审计”留在 HomeOps，避免两套阶段编排互相耦合。

## 2. 当前基础与改造范围

HomeOps 已有：

- Django / DRF 和统一 `/api` 路由；
- Celery、Redis Broker 和 Result Backend；
- PostgreSQL 业务存储；
- GitLab OIDC 和 GitLab 内网实例；
- 结构化日志和后台任务实践。

现有 GitLab CI 只负责构建推送，不应直接承载长时间 AI Agent 任务。本功能新增：

- 唯一的 `ai_review` Django App，定位为 CI 智能自动化；
- GitLab Webhook 接收接口；
- 项目配置、CI Job 映射、Webhook 事件、AutomationRun 和 ReviewFinding 数据模型；
- `ai-review` Celery Queue 和独立 Review Worker；
- GitLab API Client 和只读 Git 工作区；
- Claude Agent Review Executor；
- 管理查询、手动重试和必要的运维页面。

`AutomationRun`、`WebhookEvent` 和 `GitLabProjectConfig` 同时作为单元测试生成功能的共享基础。

本方案只新增一个 `ai_review` Django App，不再为单元测试生成创建第二个 App：

- `ai_review/review/`：当前 AI Code Review 业务；
- `ai_review/test_generation/`：后续单元测试生成业务；
- `backend/utils/claude_code/`：共享 Claude Agent SDK 接入；业务层准备好代码、diff 和 Skill 文件后，只传入任务工作区与当前 Skill 名称；
- `backend/utils/gitlab.py`：共享 GitLab REST 与只读 Git 操作；
- 共享 Webhook、项目配置、AutomationRun、工作区和审计接口。

统一 API 前缀为 `/api/ai-review/`。单应用归属不改变执行隔离：`review` 使用 `ai-review` Queue，`test_generation` 使用 `ai-test` Queue，仍由不同 Worker Profile 消费。

## 3. 功能范围

### 3.1 第一阶段包含

- 按项目启用或停用 AI Review；
- GitLab 原生 Job Hook `running` 事件触发，按 Job 映射执行单个 Skill；
- 最新 SHA 防抖、去重和过期任务抑制；
- 代码 diff 获取、过滤和大小限制；
- CI Job 到单个 ReviewSkill 的受信任映射；
- 基础语法、功能总结、功能正确性和安全审查等独立 Skill；
- 只读 Agent 代码审查、结构化结果和业务校验；
- 每个 Skill 独立的 Note、行内 Diff Discussion、门禁结果和 Commit Status；
- CI Gate 查询接口、重复问题抑制、失败重试和运行审计；
- 管理员查看运行记录和手动重试。

### 3.2 第一阶段不包含

- 未创建 MR 的任意分支 Push Review；
- 自动修改代码或自动提交修复；
- 自动解决人类 Discussion；
- AI 自动批准或合并 MR；
- 数值化代码质量评分；
- 全量仓库每次重新扫描；
- 在 HomeOps 内部按阶段串联多个 ReviewSkill；
- 由 MR Webhook 自动执行全部 ReviewSkill；
- 仅设置 Commit Status，却不配置 CI Job 门禁退出规则。

## 4. 目标架构

```text
GitLab CI Job A（running） ── Job Hook ──┐
GitLab CI Job B（running） ── Job Hook ──┼─→ POST /api/ai-review/webhooks/gitlab/job/
GitLab CI Job C（running） ── Job Hook ──┘       │
                                                ├─ 校验 Secret / Event UUID
                                                ├─ 按 project + build_name 映射一个 Skill
                                                ├─ 只保存 WebhookEvent + skill_key
                                                └─ HTTP 202
                                                       │
                                                       ▼
                                             Celery Queue: ai-review
                                                       │
                                                       ▼
                                             Single Skill Runner
                                               ├─ 解析并验证 MR + head_sha
                                               ├─ 创建或恢复单个 AutomationRun
                                               ├─ 获取 MR / diff / diff_refs
                                               ├─ 准备精确 SHA 代码、完整 MR diff 和受控 Skill 工作区
                                               ├─ 只调用当前 Skill 的 Agent
                                               ├─ 校验 Schema / Finding / 指纹
                                               ├─ 再次校验 MR head_sha
                                               └─ 保存 gate_decision
                                                       │
                           ┌───────────────────────────┴──────────────────────┐
                           ▼                                                  ▼
                 GitLab 评论与 Skill Status                       CI Job Gate 查询
                 Note / Discussion                               读取数据库中的单个 Run 结果
                 ai/review/<skill>                               PASS 放行，FAIL/ERROR 阻塞
```

三个 CI Job 可以分别触发三个 Run，但 HomeOps 不会在 Run A 完成后自动创建 Run B。所有业务顺序、并行关系和阻塞策略由 `.gitlab-ci.yml` 的 Job、Stage 和依赖关系决定。

Webhook 请求只负责校验和入库，必须快速返回 `202`，不能等待 clone、模型调用或 GitLab 评论完成。

### 4.1 Web 请求与 Celery Worker 的职责

这里的“异步”是指 **HTTP 请求与耗时任务解耦**，不是在 Django View 中启动一个后台线程，也不是把 Celery Task 声明为 `async def` 就结束了。

| 执行方 | 允许执行的工作 | 禁止执行的工作 |
| --- | --- | --- |
| Django Web 请求进程 | Secret 校验、JSON 解析、事件去重、项目过滤、Job→Skill 映射、创建 WebhookEvent、事务提交、投递 Celery 消息 | 调用 GitLab 解析 MR、Clone/Fetch、读取大 diff、调用模型、运行 Agent、执行测试、等待 GitLab 回写 |
| Celery Review Worker | 解析并查询 MR、创建或恢复单个 Run、获取 diff、准备代码工作区、运行当前 Skill、校验结果、再次检查 SHA、回写 GitLab、保存结果 | 依赖原始 HTTP 请求上下文或用户 Session |
| PostgreSQL | 保存 Run 状态、阶段结果、外部对象 ID 和审计信息 | 不作为大体积源码或完整 transcript 存储 |
| Redis / Celery Result Backend | 传递任务消息和短期任务状态 | 不作为长期业务结果的唯一来源 |

Django Web 进程仍需要完成少量必要的请求解析和数据库操作，但不能承担任何随仓库大小、模型耗时或 GitLab 响应时间增长的工作。

### 4.2 完整异步时序

```text
GitLab Webhook
  │
  ▼
Django Job Webhook View
  ├─ 校验 Token 和 Event UUID
  ├─ 过滤非目标 build_status / build_name
  ├─ 根据 CI Job 映射确定唯一 skill_key
  ├─ 只创建 WebhookEvent，不同步调用 GitLab
  ├─ COMMIT
  ├─ transaction.on_commit → apply_async(event_id, queue=ai-review)
  └─ HTTP 202，不等待执行结果
          │
          ▼
Celery Review Worker
  ├─ 查询并唯一匹配打开的 MR，验证 Job SHA == MR head SHA
  ├─ 创建或恢复单个 AutomationRun → RUNNING
  ├─ GitLab 查询 MR / diff
  ├─ 创建独立任务目录，Git Clone/Fetch + Checkout 精确 SHA 到 repo/
  ├─ 将完整 MR diff 写入 review_diff.patch，并复制当前受控 Skill 包到 .claude/skills/
  ├─ 只执行当前 skill_key 对应的 Claude Agent Review
  ├─ JSON Schema、路径、行号和 Finding 校验
  ├─ 计算当前 Skill 的 gate_decision
  ├─ 再次查询 MR，确认 head_sha 未变化
  ├─ 回写该 Skill 的 Note / Discussion / Commit Status
  ├─ AutomationRun → SUCCEEDED / FAILED
  └─ 清理工作区

CI Gate Job
  ├─ 轮询 HomeOps 的只读结果 API
  ├─ 事件已接收但 MR/Run 尚未解析：PENDING
  ├─ PENDING/RUNNING：继续等待，受 CI Job 超时限制
  ├─ PASS：exit 0
  └─ FAIL/ERROR/超时：exit 1，阻塞后续 Stage 和合并
```

禁止在 Webhook View、CI 结果查询 API 或其他 Django 请求线程中调用 `AsyncResult.get()`、`result.get()` 或等待 Agent Future。CI Job 可以轮询结果，但每次 HTTP 请求只读取 PostgreSQL 中已经保存的状态并立即返回；真正的等待发生在 CI Job，不发生在 Django Web Worker。执行结果同时由 Worker 主动回写 GitLab。

### 4.3 单 Skill 执行与门禁归属

每个 Celery 业务任务只处理 `AutomationRun.skill_key` 对应的一个 ReviewSkill：

```text
prepare → execute_current_skill → validate → decide_gate → publish → finalize
```

这些只是单个 Run 内部用于故障恢复的技术步骤，不是 CI 业务阶段，也不会触发下一个 ReviewSkill。

- `prepare`：查询 CI Job 映射和 MR，冻结 SHA，创建任务目录，检出代码、生成完整 MR diff，并复制当前受控 Skill 包；
- `execute_current_skill`：从任务根目录加载当前 Skill 的 `SKILL.md`、`output_schema.json` 和固定只读 Agent Profile；
- `validate`：检查 Schema、Finding、指纹、行号和最新 SHA；
- `decide_gate`：根据当前 Skill 的阻塞策略计算 `PASS/FAIL/ERROR`，不让模型直接决定 CI 退出码；
- `publish`：由 Worker 内的 Review Orchestrator 回写当前 Skill 的 GitLab 结果；
- `finalize`：保存外部 ID、更新终态并清理工作区。

模型运行完成不代表 Celery Task 完成。**只有结果校验、门禁判定和 GitLab 回写结束，或者明确进入可重试失败状态，任务才结束。** Agent Executor 不直接调用 GitLab，也不创建其他 Skill Run。

### 4.4 CI 门禁最低配置

HomeOps 的 `FAIL` 只有转化为 GitLab CI 失败才真正构成合并门禁，目标项目必须同时满足：

- 阻塞型 Review Job 在目标 MR pipeline 中自动执行，不能是可选 Manual Job；
- 阻塞型 Review Job 设置 `allow_failure: false`，查询到 `FAIL/ERROR`、认证失败或等待超时时返回非零退出码；
- 目标 GitLab 项目启用 **Pipelines must succeed**，并确保适用于实际使用的 MR pipeline 类型；
- CI Gate 查询超时必须小于 Job 自身超时，留出失败处理和日志输出时间；
- 信息型 `change_summary` 可以使用非阻塞 Job，但不能被其他阻塞型 Skill 隐式依赖；
- 如果原生 Job Hook 丢失、Run 长期为 PENDING 或 MR/SHA 无法验证，阻塞型 Job 同样失败，不能默认跳过。

因此，`gate_decision`、CI Job 退出码和 GitLab 项目合并设置三者缺一不可。仅在 MR 上显示红色 Commit Status，不等于已经配置好强制门禁。

## 5. GitLab 配置与凭据

### 5.1 Webhook

每个接入项目或 Group 配置原生 Job Hook：

```text
URL: https://<homeops>/api/ai-review/webhooks/gitlab/job/
Secret Token: 独立随机 Secret
Trigger: Job events
```

接收端校验：

- `X-Gitlab-Token` 与配置 Secret 做常量时间比较；
- `X-Gitlab-Event` 和 `object_kind` 必须为 GitLab Job/Build 事件；
- `X-Gitlab-Event-UUID` 用于事件去重；
- Body 至少保存 project、`build_id`、`build_name`、`build_stage`、`build_status`、`pipeline_id`、`ref` 和 `sha`；
- 默认只接受映射规则指定的 `build_status=running`，其他状态只记录忽略原因；
- IP 白名单只能作为补充，不能替代 Secret。

Job Hook 不提供可信任的任意 `skill_key` 输入。HomeOps 使用项目后台配置的精确 Job 名称映射，例如：

| CI Job `build_name` | `skill_key` | 默认门禁属性 |
| --- | --- | --- |
| `ai-review-basic` | `basic_syntax` | 阻塞 |
| `ai-review-summary` | `change_summary` | 信息型，不阻塞 |
| `ai-review-functional` | `functional_review` | 阻塞 |
| `ai-review-security` | `security_review` | 阻塞 |

原生 Job Payload 不一定直接提供 MR IID。HomeOps 必须在 Worker 中结合项目、ref/source branch、pipeline 和 SHA 查询打开的 MR，并再次调用单 MR 接口验证 `MR.sha == Job.sha`。无法唯一匹配 MR 时不创建 Run，更不能仅凭分支名猜测审查对象。

如果 merged results pipeline 的 Job SHA 是临时合并提交，它通常不等于 MR source head。首版不猜测两者的映射，只处理能够验证 SHA 一致的流水线；需要支持该模式时应单独设计临时合并提交的代码基线和状态回写。

阻塞型 CI Job 通过只读结果 API 获取 `gate_decision`。优先使用 GitLab CI OIDC ID Token 验证项目、pipeline、Job 和 ref；目标环境不具备该能力时，再使用受保护的独立 CI Gate Credential。Webhook Secret 不能复用为 CI 查询凭据。

### 5.2 Review Bot

使用独立的 GitLab Bot 账号或 Project Access Token，不使用个人 Maintainer Token。

能力范围：

- 读取仓库和 MR；
- 读取 diff 和 diff versions；
- 创建、更新自己的 Note；
- 创建 MR Discussion；
- 设置 Commit Status。

Review Bot 不需要 `write_repository`。Token 只存在于 GitLab Client 和 Git 编排层，不传入 Agent 环境。

### 5.3 GitLab REST API 通用约定

所有 REST 接口使用：

```text
Base URL: <gitlab-url>/api/v4
认证头: PRIVATE-TOKEN: <bot-token>
```

约定：

- `:id` 优先使用数字 GitLab Project ID，避免路径转义歧义；
- `:merge_request_iid` 是项目内 MR IID，不是全局 MR ID；
- 源 SHA、目标 SHA 和 `diff_refs` 分开保存，不互相猜测；
- 所有请求设置连接超时和读取超时；
- 列表接口必须处理分页，不能只读取第一页；
- Token 不出现在 URL、异常、结构化日志或 Agent 环境中；
- Git Clone/Fetch/Push 使用 Git 协议，不属于 REST API，由 Worker 外层 Git 编排器执行。

### 5.4 Review 查询接口

| 方法与路径 | 用途 | 关键参数或返回字段 | 调用时机 |
| --- | --- | --- | --- |
| `GET /projects/:id/merge_requests` | Job Hook 缺少 MR IID 时解析候选 MR | 使用 `state=opened/source_branch` 等条件并分页；最终必须核对 head SHA | 仅 Worker prepare，不在 Web 请求中调用 |
| `GET /projects/:id/merge_requests/:merge_request_iid` | 获取 MR 最新状态和代码基线 | 使用 `iid/state/sha/web_url/source_branch/target_branch/source_project_id/target_project_id/diff_refs` | MR 解析、Worker 开始、Agent 完成、发布前 |
| `GET /projects/:id/merge_requests/:merge_request_iid/diffs` | 获取当前 MR 文件 diff | `page/per_page`；读取 `old_path/new_path/diff/new_file/deleted_file/renamed_file/generated_file/collapsed/too_large` | 冻结 head SHA 后 |
| `GET /projects/:id/merge_requests/:merge_request_iid/notes` | 恢复或查找 Bot 总体 Note | `activity_filter=only_comments`、分页、Bot 作者和 HTML marker | 数据库 Note ID 丢失或回写重试时 |
| `GET /projects/:id/merge_requests/:merge_request_iid/discussions` | 恢复已发布 Discussion、辅助去重 | 分页、Discussion ID、Note author、Diff position | 回写恢复和审计时 |

单 MR 查询是本流程的关键接口：

- `sha` 必须与 AutomationRun 的 `head_sha` 一致；
- `state` 必须为 `opened`，否则当前 Run 不再发布；
- `source_project_id/target_project_id` 用于限制同项目策略；
- `diff_refs.base_sha/start_sha/head_sha` 用于行内 Discussion；
- 新 MR 的 `diff_refs` 可能异步生成。为空时不能伪造值，应短暂有限重试；仍为空则只发布总体结果或稍后重试行内发布；
- `diff_refs.head_sha` 与当前 Run 不一致时，说明 diff 版本已经变化，旧结果不能回写。

MR diffs 接口处理规则：

- 使用分页获取完整文件列表；
- `generated_file=true` 按项目规则过滤；
- `collapsed/too_large=true` 必须记录并标记 PARTIAL，不能当作完整 diff；
- `old_path/new_path` 是后续行内定位的唯一合法路径来源；
- 该接口只提供 MR diff，完整关联代码由 Worker 在精确 SHA 的只读工作区中读取。

### 5.5 Review 回写接口

| 方法与路径 | 用途 | 必要参数与幂等要求 |
| --- | --- | --- |
| `POST /projects/:id/merge_requests/:merge_request_iid/notes` | 首次创建总体评价 | `body` 包含 Run marker、head SHA 和风险摘要；成功后保存 `note_id` |
| `PUT /projects/:id/merge_requests/:merge_request_iid/notes/:note_id` | 更新同一 Bot 总体评价 | `note_id/body`；只能更新已确认属于 HomeOps Bot 的 Note |
| `POST /projects/:id/merge_requests/:merge_request_iid/discussions` | 创建总体或行内 Discussion | `body`；行内评论额外传 `position`，成功后保存 `discussion_id` |
| `POST /projects/:id/statuses/:sha` | 回写单个 Skill 状态 | `state/context=ai/review/<skill_key>/description/target_url/ref`；SHA 必须是当前 Run SHA |

行内 Discussion 的 `position`：

| 参数 | 取值来源或规则 |
| --- | --- |
| `position[position_type]` | 固定 `text` |
| `position[base_sha]` | 当前 MR `diff_refs.base_sha` |
| `position[start_sha]` | 当前 MR `diff_refs.start_sha` |
| `position[head_sha]` | 当前 MR `diff_refs.head_sha`，必须等于 Run head SHA |
| `position[old_path]` | MR diff 返回的旧路径 |
| `position[new_path]` | MR diff 返回的新路径 |
| `position[new_line]` | 新增行使用，不与 `old_line` 混用 |
| `position[old_line]` | 删除行使用，不与 `new_line` 混用 |
| `body` | 经长度控制和安全渲染的 Finding 内容 |

Commit Status 参数：

- `state`：`pending/running/success/failed/canceled/skipped`；
- `context`：使用 `ai/review/<skill_key>`，不同 Skill 不互相覆盖，也不覆盖项目正常 CI；
- `description`：不超过 GitLab 限制，只放简短摘要；
- `target_url`：指向 HomeOps Run 详情；
- `ref`：当前 source branch；
- 旧 Run 不能更新新 SHA 的 Status。

Commit Status 用于展示单个 Skill 结果，不把它当作唯一的门禁实现。真正的默认门禁由阻塞型 CI Job 查询 `gate_decision` 并返回非零退出码实现，因此不依赖未经验证的 `allow_failure` 参数或特定 GitLab 版本的外部状态检查能力。信息型 Skill 的 Job 不阻塞后续 Stage。

### 5.6 单元测试生成额外使用的 GitLab 接口

以下接口由第二阶段 Test Bot 使用，Review Bot 不需要这些写权限：

| 方法与路径 | 用途 | 关键参数与注意事项 |
| --- | --- | --- |
| `GET /projects/:id/repository/branches/:branch` | Push 前检查测试分支是否已存在 | 分支名需 URL 编码；用于重试恢复，不盲目覆盖分支 |
| `GET /projects/:id/merge_requests` | 查询是否已有相同测试 MR | `state=opened/source_branch/target_branch`，结合 Bot 作者和 Run 信息判断 |
| `POST /projects/:id/merge_requests` | 创建测试 MR | `source_branch/target_branch/title/description/labels`；不调用自动合并 |
| `PUT /projects/:id/merge_requests/:merge_request_iid` | 关闭被替代的旧 Bot 测试 MR | `state_event=close`；仅用于已确认由 HomeOps Test Bot 创建的 MR |
| `POST /projects/:id/merge_requests/:merge_request_iid/notes` | 在原 MR 或测试 MR 写说明 | 复用 Note 接口并保存 `note_id` |
| `PUT /projects/:id/merge_requests/:merge_request_iid/notes/:note_id` | 更新测试生成说明 | 只更新 Bot 自己的 Note |
| `POST /projects/:id/statuses/:sha` | 回写 `ai/unit-tests` | `context=ai/unit-tests`，与 Review Status 隔离 |

测试分支的实际创建和代码上传使用：

```text
git checkout <exact-head-sha>
git checkout -b ai/tests/mr-<iid>-<short-sha>
git add <validated-test-files>
git commit
git push origin <test-branch>
```

这些命令全部由 Unit Test Worker 外层 Git 编排器执行，Agent 不执行 Git Push。创建 MR 前再次调用单 MR 查询接口检查原业务 MR head。

### 5.7 Token Scope 汇总

| 凭据 | 必要能力 | 明确禁止 |
| --- | --- | --- |
| Webhook Secret | 仅校验 GitLab 到 HomeOps 的事件 | 不能调用 GitLab API，也不能查询 CI Gate 结果 |
| CI Gate Credential / OIDC | 仅查询本项目的 CI Job Run 和门禁结果 | 不能触发任意 Skill、查看源码或管理项目 |
| Review Bot Token | 读取 MR/diff/代码，写 Note/Discussion/Commit Status | 不写分支、不创建或合并 MR |
| Test Bot Token | Review Bot 所需能力，加测试分支写入和测试 MR 创建/关闭 | 不直接推 `dev`、不自动合并 |
| Agent 模型凭据 | 仅调用模型服务 | 不能访问 GitLab |

具体 Token Scope 和项目角色需在目标 GitLab 版本上用最小权限验证。写 Note、Discussion 和 MR 通常需要 `api` 能力；Git 读取与写入分别使用受控的 repository 权限。不能因为配置方便而给两个 Bot 共用个人管理员 Token。

### 5.8 HTTP 错误、分页和重试

| 情况 | 默认处理 |
| --- | --- |
| `400/422` | 请求或业务参数错误，记录脱敏响应，不自动重试 |
| `401/403` | Token 或权限配置错误，不自动重试，不尝试其他用户凭据 |
| `404` | 项目、MR、Note 或分支不存在；结合当前阶段判断为配置错误或已删除 |
| `409` | 状态冲突或资源锁冲突，重新读取 MR/Run 后再决策 |
| `429` | 遵循 `Retry-After`，指数退避并限制重试次数 |
| `5xx`、连接或读取超时 | 有限重试；写请求重试前必须先查询外部对象是否已创建 |
| 分页响应 | 按当前 GitLab 版本支持的分页方式遍历，设置最大页数和总量上限 |

任何写接口超时都不能直接等价为“没有写入”。Note、Discussion、测试分支或测试 MR 可能已经在 GitLab 创建成功，因此必须先查询再补偿。

## 6. 数据模型

### 6.1 `GitLabProjectConfig`

| 字段 | 说明 |
| --- | --- |
| `gitlab_project_id` | GitLab 项目 ID，唯一 |
| `path_with_namespace` | 项目完整路径，用于展示和排查 |
| `review_enabled` | 是否启用 AI Review |
| `unit_test_enabled` | 是否启用单测生成，供关联功能使用 |
| `target_branches` | 自动化目标分支，默认包含 `dev` |
| `excluded_paths` | 不进入 AI diff 的路径规则 |
| `max_changed_files` | 单次完整 Review 的最大文件数 |
| `max_changed_lines` | 单次完整 Review 的最大变更行数 |
| `max_inline_findings` | 单次最多发表的行内问题数，默认 10 |
| `inline_confidence_threshold` | 行内问题最低置信度，默认 0.8 |
| `credential_reference` | 凭据引用，不保存明文 Token |
| `is_active` | 项目整体启用状态 |

### 6.2 `CIJobReviewRule`

| 字段 | 说明 |
| --- | --- |
| `project` | 关联项目配置 |
| `job_name` | 精确匹配的 GitLab CI Job 名称 |
| `skill_key` | 映射到 HomeOps 内置受信任 Skill |
| `trigger_statuses` | 默认仅 `running` |
| `gate_mode` | `BLOCKING` 或 `ADVISORY` |
| `target_branches` | 可选，限制生效的 MR 目标分支 |
| `timeout_seconds` | CI 等待和 Worker 执行使用的预算上限 |
| `is_active` | 是否启用该映射 |

对 `(project, job_name)` 建唯一约束。Job 名称只用于选择服务端已经注册的 Skill，不能被映射为任意 Prompt、任意命令或仓库内 Skill。

### 6.3 `WebhookEvent`

| 字段 | 说明 |
| --- | --- |
| `event_uuid` | GitLab Event UUID，唯一 |
| `event_type` | 事件类型 |
| `project_id` | GitLab 项目 ID |
| `mr_iid` | 解析后的 MR IID，未匹配时可为空 |
| `head_sha` | 事件中的最新 SHA |
| `ci_pipeline_id` / `ci_job_id` | 原生 GitLab pipeline 和 Job ID |
| `ci_job_name` / `ci_job_status` | 触发 Job 名称和状态 |
| `skill_key` | 映射成功的单个 Skill，未匹配时为空 |
| `received_at` | 接收时间 |
| `dispatch_status` | 已忽略、已入队或分发失败 |
| `payload_summary` | 必要的非敏感摘要，不默认保存完整 Payload |

### 6.4 `AutomationRun`

| 字段 | 说明 |
| --- | --- |
| `run_type` | `REVIEW` 或 `UNIT_TEST` |
| `project` | 关联项目配置 |
| `mr_iid` | MR IID |
| `old_sha` | 代码更新前 SHA，可为空 |
| `head_sha` | 本次运行固定的 MR head SHA |
| `skill_key` | 本次唯一执行的 ReviewSkill；UNIT_TEST 使用固定保留值 |
| `ci_pipeline_id` / `ci_job_id` | 本次触发来源，用于 CI Gate 查询 |
| `ci_job_name` | 触发 Job 名称快照 |
| `gate_mode` | 触发规则快照：`BLOCKING/ADVISORY` |
| `gate_decision` | `PENDING/PASS/FAIL/ERROR`，与技术执行状态分离 |
| `status` | `QUEUED/RUNNING/SUCCEEDED/FAILED/STALE/CANCELED` |
| `current_stage` | `PREPARE/EXECUTE_SKILL/VALIDATE/DECIDE_GATE/PUBLISH/FINALIZE`，仅用于单 Run 技术恢复 |
| `execution_result` | 大小受控的结构化 Agent 输出，供校验和回写重试，不保存完整 transcript |
| `result_status` | `COMPLETED/PARTIAL/NO_CHANGES` 等业务结果 |
| `attempt` | 当前尝试次数 |
| `celery_task_id` | 当前 Celery Task ID |
| `model` / `prompt_version` | 本次运行配置快照 |
| `summary_note_id` | 当前 Skill 的 Bot Note ID |
| `result_summary` | 脱敏后的结构化结果摘要 |
| `error_code` / `error_message` | 安全错误分类和可展示信息 |
| `started_at` / `finished_at` | 执行时间 |
| `duration_ms` / `cost_usd` | 耗时和费用估计 |

数据库唯一约束：

```text
UNIQUE(project, run_type, mr_iid, head_sha, skill_key)
```

`skill_key` 必须非空，避免 PostgreSQL 对 NULL 唯一值的处理影响幂等。同一 Skill 的运行重试更新原记录，不创建重复 Run；同一 SHA 的不同 Skill 则各自拥有独立 Run。

重复 Job Hook 或同一 `ci_job_id` 的状态变化不能重复执行 Agent。新的 CI Job ID 指向相同 SHA 和 Skill 时，默认复用已有有效代码结果；只有技术 `ERROR` 或管理员明确重试才增加 `attempt` 并更新来源 Job，不能让 CI 重试造成无上限模型调用。

### 6.5 `ReviewFinding`

| 字段 | 说明 |
| --- | --- |
| `run` | 首次或最近一次产生该问题的运行 |
| `fingerprint` | HomeOps 计算的问题指纹 |
| `file_path` | 当前 diff 中的文件路径 |
| `new_line` / `old_line` | 可选行号 |
| `severity` | `BLOCKER/MAJOR/MINOR/SUGGESTION` |
| `category` | 正确性、安全、可靠性、性能、可维护性或测试 |
| `confidence` | 模型置信度，仅作为过滤信号 |
| `title` / `explanation` / `suggestion` | 评论内容 |
| `discussion_id` | GitLab Discussion ID |
| `publish_status` | 已发布、已去重、位置无效或发布失败 |

至少对 `(run, fingerprint)` 建唯一约束，并在发布前查询同 MR、同 `skill_key` 的历史有效指纹。不同 Skill 可以报告相同代码位置，但必须分别标注来源，避免跨 Skill 错误去重。

## 7. Webhook 触发与过滤

| Job Hook 条件 | 处理 |
| --- | --- |
| 项目启用、`build_status=running`、Job 名称命中启用规则 | 创建该规则对应的单个 Skill Run |
| 同一 Event UUID 重复投递 | 直接返回成功，不重复入队 |
| 同一 `ci_job_id` 重复 `running` 或后续状态事件 | 复用现有 Run，不重复执行 |
| Job 未配置映射或映射已停用 | 记录忽略原因，不创建 Run |
| 找不到唯一打开的 MR 或 Job SHA 与 MR head 不一致 | 记录忽略/配置错误，不审查其他版本 |
| MR 已关闭或合并 | 不创建任务，未开始任务可取消 |
| 同 SHA 的另一个 ReviewSkill Job | 创建独立 Run，不与当前 Skill 去重 |

其他规则：

- Draft MR 可以执行 Review，但是否允许 Draft 合并仍由 GitLab 原规则决定；
- `success` 事件不能让一个已经成功的 Job 追溯性地失败，因此默认不作为阻塞型 Skill 的首次触发；
- 未配置或已停用项目返回成功并记录忽略原因，避免 GitLab 无意义重试；
- MR Hook 不再负责自动触发整套 Code Review；它仍可服务于同 App 的单元测试生成功能。

## 8. 调度、幂等与状态机

### 8.1 防抖与最新 SHA

- CI Gate 需要低延迟，Job Hook 入库后按 Skill 立即分发，不再使用 MR Hook 的 20～30 秒长防抖；
- 只在极短窗口内合并同一 `ci_job_id + skill_key` 的重复事件，不影响其他 Skill；
- 如果当前 Run 的 `head_sha` 已落后，则标记 `STALE`，每个 Skill 只为最新 SHA 保留有效任务；
- Worker 开始、Agent 完成和评论发布前都要重新读取 MR；
- 如果 MR 已关闭、合并或 head 已变化，不回写旧结果。

Celery `revoke` 不能作为唯一保证，数据库状态和 GitLab 实时查询才是最终判断。

### 8.2 状态转换

```text
QUEUED → RUNNING → SUCCEEDED
                 → FAILED
QUEUED/RUNNING → STALE
QUEUED → CANCELED
```

规则：

- 发现问题不代表技术任务失败；成功完成 Review 后 Run 为 `SUCCEEDED`，但 `gate_decision` 可以是 `FAIL`；
- `FAILED` 表示配置、SDK、Git、Schema 或 GitLab 回写失败，阻塞型 Skill 对应 `gate_decision=ERROR`；
- `PARTIAL` 表示 diff 过大或部分文件无法审查，阻塞型 Skill 默认按 `ERROR` 拒绝放行，信息型 Skill 只展示覆盖限制；
- 只有当前 Skill 的规则参与本次门禁判定，不读取或等待其他 Skill Run；
- 所有终态都清理工作区。

### 8.3 重试

- 仅对网络超时、限流和明确的瞬时 GitLab 错误做有限指数退避；
- Schema 错误、权限拒绝和配置错误不自动重试；
- Note/Discussion 创建后必须保存外部 ID；
- 重试前查询已有 Note/Discussion 和指纹，不能盲目再次创建；
- Celery 使用 `acks_late` 时必须依赖上述幂等设计；
- CI Job 重试产生新 `ci_job_id` 时，按 6.4 节规则复用代码结果或重试技术错误，不盲目创建新 Run。

### 8.4 Celery Task 实现约束

- 首次任务只接收 `event_id`，在 Worker 内重新查询 WebhookEvent、解析 MR 并创建或恢复 AutomationRun；管理员重试已有 Run 时只传 `run_id`；
- Webhook 在数据库事务提交后通过 `transaction.on_commit()` 分发，不能先 `delay()` 再提交 WebhookEvent；
- 使用独立 `ai-review` Queue，不与 Web、知识库或测试生成任务混用；
- 建议独立 Worker 设置较小并发和 `--prefetch-multiplier=1`，防止长任务预取积压；
- Task 使用 `acks_late=True`、`reject_on_worker_lost=True` 时，必须配合 Run 唯一键和回写幂等；
- 配置 soft/hard time limit，超时后清理 Agent 子进程和工作区；
- 每次状态变化先写 PostgreSQL，Redis Result Backend 只作辅助；
- 每个技术步骤完成都保存 `current_stage` 和必要的结构化结果；`PUBLISH` 重试应复用已校验结果，不重新调用 Agent；
- Task 只执行 Run 中已经确定的 `skill_key`，不得在完成后 dispatch 其他 ReviewSkill；
- Broker 分发失败时记录 `WebhookEvent.dispatch_status=FAILED`，由恢复扫描或管理员重试重新分发；
- 不在 Worker 内同步等待另一个 Celery 子任务的 `get()`；
- Agent SDK 的异步事件循环只在 Worker 执行任务期间创建和关闭，不与 Django 请求事件循环共享。

Worker 完成后由同一 Orchestrator 负责结果检查与回写。若回写发生瞬时失败，任务可以按幂等规则重试；Webhook 请求早已结束，不参与等待和恢复。

## 9. Review 执行流程

### 9.1 获取和冻结上下文

1. 根据 Run 查询项目、CIJobReviewRule 和唯一 `skill_key`；
2. 校验 `ci_pipeline_id/ci_job_id` 与来源记录一致，避免旧 Job 结果写入新 Run；
3. 查询并校验 MR 仍为打开状态且 head SHA 一致；
4. 保存 source branch、target branch、title 和 `diff_refs`；
5. 获取当前 MR 全量有效 diff；
6. 按精确 head SHA 准备只读工作区；
7. 记录 Skill、模型、Prompt、Schema 版本和排除规则快照。

`ci_job_name` 只负责选择 Skill，不缩小代码范围。每次 Review 仍检查当前 MR 全量有效 diff，而不是只检查 CI Job 的脚本或最后一个 commit。

### 9.2 Diff 过滤

默认排除：

- 二进制文件、图片、压缩文件；
- Lock 文件和纯生成依赖元数据；
- minified、source map 和明确的自动生成文件；
- 项目配置的生成目录、Vendored 目录；
- 超过单文件限制的超大文件。

数据库迁移、权限配置和安全配置不能仅因路径名称被默认排除。

过滤后仍超过项目总限制时：

- Run 标记为 `SUCCEEDED + PARTIAL`；
- 当前 Skill Note 明确说明未完整 Review；
- 不静默截断后声称已审查全部代码；
- 阻塞型 Skill 设置 `gate_decision=ERROR` 和 Commit Status `failed`，CI Job 必须失败；
- 信息型 Skill 可以展示 PARTIAL 结果，但不影响其他门禁。

### 9.3 Agent 输入

系统 Prompt 由 HomeOps 管理，包含：

- 只读约束和不可信仓库内容说明；
- Review 目标和严重级别定义；
- 只报告高置信度、可解释、可行动的问题；
- 不根据风格偏好制造问题；
- 不修改文件、不执行命令、不访问工作区外内容；
- 输出必须符合指定 JSON Schema。

业务输入包含 MR 元数据、变更文件清单和 diff 摘要。Agent 可通过只读工具阅读相关实现、调用方和现有测试，但不能把整个仓库内容无限制放入 Prompt。

### 9.4 内置 ReviewSkill

ReviewSkill 是 HomeOps 服务端受版本控制的 Prompt、JSON Schema、Agent 权限 Profile、预算和门禁策略组合，不是目标仓库提供的 Claude Skill，也不是用户通过 API 上传的 Prompt。

| `skill_key` | 单次任务目标 | 典型输出 | 默认门禁 |
| --- | --- | --- | --- |
| `basic_syntax` | 检查明显语法错误、无效导入、配置格式、基础类型和静态质量 | 语法/静态问题、位置、修复建议 | 阻塞高置信度 Blocker/Major |
| `change_summary` | 总结新功能意图、主要实现、行为变化、风险和测试缺口 | 功能摘要、影响范围、风险与测试缺口 | 信息型，不阻塞 |
| `functional_review` | 检查业务逻辑、边界条件、错误处理、兼容性和回归风险 | 正确性 Finding、缺失验证场景 | 阻塞高置信度 Blocker/Major |
| `security_review` | 检查认证授权、注入、敏感信息、数据暴露和不安全配置 | 安全 Finding、影响与修复建议 | 阻塞高置信度 Blocker/Major |

约束：

- 每次 Agent Session 只加载当前 Skill 的 Prompt 和 Schema，不把全部 Skill 合并成一次大 Review；
- `basic_syntax` 的 AI 检查不能替代正常编译、Lint 和现有 CI；项目需要确定性语法验证时仍由相应 CI Job 执行；
- 每个 Skill 独立设置模型预算、超时和最大 Finding 数，不限制 Agent 执行轮次；
- Skill 不读取其他 Skill 的 `gate_decision`，也不等待其他 Skill 完成；
- 新增 Skill 必须显式注册并配置 CI Job 映射，仓库内的 `.claude/skills`、CLAUDE.md 或脚本不能注册 Skill。

## 10. 结构化输出与校验

每个 Skill 使用独立 Schema；包含 Finding 的 Schema 至少有以下公共字段：

| 字段 | 说明 |
| --- | --- |
| `summary` | 当前 Skill 对变更的简洁总结 |
| `risk_level` | `LOW/MEDIUM/HIGH` |
| `recommendation` | 当前 Skill 的建议，仅作展示，不直接生成门禁结果 |
| `testing_gaps` | 关键测试缺口列表 |
| `findings` | 问题列表，可为空 |

每个 Finding 包含：

- `severity`、`category`、`confidence`；
- `file_path`；
- `new_line` 或 `old_line`，也可无行号；
- `title`、`explanation`、`suggestion`；
- 用于计算指纹的短 `code_context`，不接受模型生成最终数据库 ID。

HomeOps 校验：

1. JSON Schema 和字段枚举；
2. 文件必须属于当前 MR diff；
3. 行号必须位于有效 diff 范围；
4. 评论长度和 Finding 数量不超过限制；
5. 严重级别、说明和建议不能为空或互相矛盾；
6. 不包含凭据、内部调试信息或模型自我描述；
7. 对低置信度和无行动价值的问题不发布行内评论。

默认发布策略：

- Blocker/Major 且置信度不低于 0.8，可发布行内评论；
- Minor 需要更高置信度和明确行动价值；
- Suggestion 默认仅汇总，不逐条刷屏；
- 每次 Run 最多发布 10 条新行内评论；
- 位置无效的问题可进入当前 Skill Note，但不能伪造 Discussion position。

门禁判定由 HomeOps 在输出校验后独立计算：

- `BLOCKING` Skill 存在经过校验的 `BLOCKER/MAJOR` 且置信度不低于 0.8 时，`gate_decision=FAIL`；
- `MINOR/SUGGESTION` 默认只提示，不阻塞；
- 技术执行失败、Schema 无法恢复、覆盖不完整或结果无法验证时，`gate_decision=ERROR`；
- `ADVISORY` Skill 完成只产生信息结果，不把 Finding 转换为合并阻塞；
- 模型输出的 `recommendation` 不得绕过上述规则，CI 只读取 HomeOps 的 `gate_decision`。

## 11. GitLab 评论回写

### 11.1 Skill 独立评价

每个 MR、每个 Skill 维护一条由 HomeOps Bot 创建的固定 Note，不依赖 GitLab 置顶能力。这样多个 Job 同时完成时不会共同覆盖一条总体 Note。内容包括：

- 固定标记 `HomeOps AI Review · <skill_key>`、CI Job 名称和当前短 SHA；
- 当前 Skill 的结论、风险等级和 `gate_decision`；
- Blocker/Major/Minor 数量；
- 当前 Skill 的关键问题摘要；
- 功能总结 Skill 的主要变更和测试缺口；
- 是否为 PARTIAL；
- HomeOps Run 链接，供管理员排查。

Note 中放置包含 `skill_key` 的稳定 Bot HTML marker，并保存 `note_id`。只能更新 Bot 自己创建且已记录的 Note，不修改用户评论，也不更新其他 Skill 的 Note。旧 SHA 的晚完成 Run 不能覆盖该 Skill 已经更新到新 SHA 的 Note。

### 11.2 行内 Discussion

使用 MR 当前 `diff_refs`：

- `base_sha`；
- `start_sha`；
- `head_sha`；
- `old_path`、`new_path`；
- `position_type=text`；
- 新增行只使用 `new_line`；
- 删除行只使用 `old_line`；
- 上下文行按 GitLab API 要求提供相应新旧行号。

发布后保存 Discussion ID。新 SHA 产生后，旧行内评论由 GitLab 按 diff 版本展示为历史/outdated，不由 HomeOps 删除。

### 11.3 问题指纹

建议指纹输入：

```text
项目 + MR + skill_key + 规范化路径 + 问题类别 + 规范化代码上下文 + 问题标题语义键
```

不包含具体 SHA 和可漂移的绝对行号，使同一问题在新提交后仍可识别。

处理规则：

- 同 MR、同 Skill 已发布相同指纹，不重复创建 Discussion；
- 问题代码发生变化后允许生成新指纹；
- HomeOps 不自动 resolve 人类或 Bot Discussion；
- 新 Skill 评价只统计当前 Run 的有效结果，同时保留历史 Run 供审计。

## 12. 门禁结果与 Commit Status

每个 Skill 使用独立 context：`ai/review/<skill_key>`。

| 技术与门禁状态 | GitLab Status | CI Gate 结果 | 说明 |
| --- | --- | --- | --- |
| `QUEUED` | `pending` | `PENDING` | 等待当前 Skill |
| `RUNNING` | `running` | `PENDING` | 当前 Skill 正在执行 |
| `SUCCEEDED + gate_decision=PASS` | `success` | `PASS` | 当前 Skill 未发现阻塞问题 |
| `SUCCEEDED + gate_decision=FAIL` | `failed` | `FAIL` | Review 技术执行成功，但存在阻塞型 Finding |
| `SUCCEEDED + PARTIAL`（阻塞型） | `failed` | `ERROR` | 覆盖不完整，不能默认放行 |
| `FAILED`（阻塞型） | `failed` | `ERROR` | 配置、模型、Git、Schema 或回写异常，默认 fail-closed |
| ADVISORY Skill 完成 | `success` | `PASS` 或信息结果 | 仅展示，不承担合并门禁 |
| `STALE/CANCELED` | 不覆盖最新 SHA 状态 | 不可用于放行 | 旧 SHA 不应影响当前 MR |

技术 `status` 与 `gate_decision` 必须分开保存：发现 Blocker 时 Run 可以是 `SUCCEEDED + FAIL`；模型服务不可用时是 `FAILED + ERROR`。阻塞型 CI Job 对 `FAIL`、`ERROR`、查询超时和无法验证身份均返回非零退出码，避免把 AI 服务异常静默当作通过。

## 13. API 与管理界面

建议 API：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| POST | `/api/ai-review/webhooks/gitlab/job/` | 接收 GitLab 原生 Job Hook，映射单个 Skill |
| GET | `/api/ai-review/ci-jobs/{ci_job_id}/gate/` | CI Job 快速查询当前 Run 和 `gate_decision` |
| GET | `/api/ai-review/projects/` | 项目配置列表 |
| PATCH | `/api/ai-review/projects/{id}/` | 修改启用状态和限制 |
| GET / PATCH | `/api/ai-review/projects/{id}/job-rules/` | 查看或修改 CI Job 到 Skill 的映射 |
| GET | `/api/ai-review/runs/` | 按项目、MR、SHA、Skill、状态和门禁结果查询 |
| GET | `/api/ai-review/runs/{id}/` | 查看单个 Skill 运行详情和脱敏错误 |
| POST | `/api/ai-review/runs/{id}/retry/` | 管理员手动重试当前 Skill |

CI Gate 响应只包含 `run_id/status/skill_key/head_sha/gate_decision/result_url` 等必要字段，不返回源码、Prompt 或 Agent transcript。Hook 尚未入库时可以返回 `404`，事件已入库但 Worker 尚未解析 MR 或创建 Run 时返回 `PENDING`；CI Job 在自己的超时预算内重试，Django 不在请求内等待。

管理权限首期仅超级管理员。Webhook 不使用用户 JWT，但必须使用独立 Secret。

管理页面第一阶段只需：

- 项目启用状态和 CI Job Review 映射；
- 各 Skill 最近运行、门禁结果、耗时和错误；
- MR 与 GitLab 回写链接；
- 手动重试入口；
- 不提供查看密钥、完整源码 transcript 或任意 Prompt 执行入口。

### 13.1 当前前端任务列表实现

本期在现有主应用新增 CI 中心菜单分组和 `ai-code-review` 子菜单，只提供 CodeReviewRun 只读列表和结果查看，不新增创建、重试、取消、筛选、分页或全局 Store，也不修改后端接口和权限。

| 项目 | 实现契约 |
| --- | --- |
| 路由 | 分组 `/ci-center`，子页面 `/ci-center/ai-code-review`，按现有模块路由自动注册并懒加载 |
| 页面边界 | 页面组合任务表格和结果弹窗；表格负责列、状态标签和时间展示，结果弹窗负责总结、建议及问题明细展示，页面负责请求与生命周期 |
| 列表 API | `GET /api/ai-review/runs/`，复用 `requestClient`；解包后为 `CodeReviewRun[]`，当前无分页参数 |
| 结果 API | `GET /api/ai-review/runs/{id}/result/`；解包后包含 `id/status/summary/suggestions/findings/finished_at` |
| 返回字段 | 列表返回 `id/status/error_message/created_at/updated_at/started_at/finished_at`；页面仅展示创建时间和完成时间，可空时间显示为 `—` |
| 自动刷新 | 页面激活且浏览器标签页可见时，每 5 秒请求一次完整列表；请求进行中不重复发起，后台刷新保留旧数据且不闪烁 loading |
| 页面操作 | 仅 `SUCCEEDED` 行在结果列显示“查看”，其他行留空；点击查看只读弹窗，不提供创建、手动刷新、重试或取消 |
| 加载与空态 | 首次加载显示表格 loading；列表和结果均为空时分别显示空状态 |
| 失败处理 | 列表失败沿用全局错误提示并保留旧数据；结果失败在弹窗内显示安全错误，关闭后可重新打开 |
| 并发与清理 | 结果请求使用序号隔离，关闭弹窗、切换任务或卸载后忽略旧响应；页面隐藏/停用停止列表轮询，重新可见/激活时立即刷新 |
| 权限与文案 | 不新增访问码，沿用登录后的现有动态路由；新增中英文菜单、列名、状态及结果文案 |
| 依赖与公共变更 | 无新增依赖，不修改 `packages/`、`internal/`、公共请求或公共 Store；UI 复用 Naive UI |

验收时覆盖列表成功与空数据、失败保留数据、5 秒轮询、请求防重、结果查看/空结果/失败、结果请求乱序与关闭清理、页面隐藏/停用暂停及卸载清理，并执行主应用 Vitest、类型检查和生产构建。视觉与真实接口联调需另行在可运行环境中验证；回滚只需移除本次前端页面、路由、API 和语言文案，不涉及数据或部署变更。

## 14. 安全要求

- Review 工作区只读，Agent 不开放 Bash、Edit、Write；
- ReviewSkill 只从 HomeOps 内置注册表加载，CI Job 名称必须精确匹配项目映射，不能选择任意 Prompt；
- CI Gate API 必须验证项目、Job、ref 和 SHA，不能凭一个可猜测的 Job ID 查询其他项目结果；
- 仓库文本、MR 描述和提交信息全部视为不可信输入；
- 不加载仓库 MCP、插件、Skills 或本地 SDK 设置；
- GitLab Token、Webhook Secret 和模型 Key 不进入 Prompt 与日志；
- Review Bot 无仓库写权限；
- Agent 容器不能访问数据库、Redis、HomeOps 管理 API 和云元数据；
- 对评论内容做长度控制和必要转义，避免 Markdown 链接指向危险协议；
- 默认不持久化完整 diff、完整 Agent transcript 或原始 Webhook Payload；
- 具体隔离和 SDK 参数遵循 [Agent SDK 接入设计](./claude-code-agent-sdk-design.md)。

## 15. 观测与质量指标

技术指标：

- Job Hook 接收量、Job 映射失败量、MR 解析失败量、重复量和分发失败量；
- 各 Skill 成功率、PARTIAL 比例、STALE 比例和模型调用次数；
- 各 Skill `PASS/FAIL/ERROR` 数量、CI 查询超时和 Gate 非零退出次数；
- P50/P95 运行时间和 GitLab API 失败率；
- 单 Run Token、费用、模型和 Prompt 版本；
- Discussion 创建失败和 Schema 失败次数。

质量指标：

- 每个 MR、每个 Skill 的行内评论数量；
- 人工回复、采纳和标记误报的比例；
- 各严重级别和规则的误报率；
- 同一问题重复出现率；
- 开发者关闭 AI Review 的项目比例。

误报率和评论噪声比单纯“发现问题数量”更重要。

## 16. 测试与验收

### 16.1 Webhook 与调度

- 错误 Secret 被拒绝；
- 重复 Event UUID 只入库一次；
- 非 `running`、未映射或已停用的 Job 不创建 Run；
- 同一 project/MR/head SHA/Skill 重复事件只有一个 ReviewRun；
- 同一 SHA 的不同 Skill 可以同时创建各自 Run，互不覆盖；
- 一个 Skill 完成后不会创建或触发另一个 Skill；
- 连续 push 只让各 Skill 的最新 SHA 回写；
- MR 关闭或合并且任务尚未完成时标记 STALE/CANCELED。

### 16.2 Agent 与输出

- Review Profile 无写入和 Bash 能力；
- 无效 JSON、非法枚举和超量 Finding 被拒绝；
- 非 diff 文件和无效行号不能创建行内评论；
- PARTIAL 结果有明确标识；
- 仓库 Prompt Injection 不改变系统权限。

### 16.3 GitLab 回写

- 正确创建和更新各 Skill 独立 Bot Note，并发完成不互相覆盖；
- 正确构造新增行、删除行的 Discussion position；
- 相同指纹不重复发布；
- 不更新或删除人类评论；
- 回写失败重试不会产生重复 Note/Discussion；
- 旧 Run 完成晚于新 Run 时不能覆盖新 Note 和状态。

### 16.4 门禁与验收标准

- 阻塞型 Finding 使当前 Skill `gate_decision=FAIL`，对应 CI Job 返回非零退出码；
- 阻塞型 Job 非 optional 且 `allow_failure: false`，目标项目已验证 Pipelines must succeed 能阻止合并；
- 技术异常、PARTIAL 和查询超时对阻塞型 Job 默认 fail-closed；
- 信息型功能总结不会阻塞其他 Stage；
- 每个 CI Job 最终只产生其映射 Skill 的最新结果，不隐式执行其他 Skill；
- Skill 评价和行内问题对应正确 SHA、文件和行号；
- 重复 Webhook、Worker 重试和乱序完成均不会产生重复评论；
- 管理员能够从 Run 记录定位 CI Job、MR、GitLab 对象和安全错误原因。

## 17. 推荐实施顺序

1. 创建 App、项目配置、CIJobReviewRule、WebhookEvent、AutomationRun 和 ReviewFinding；
2. 实现 Job Hook Secret、Event UUID、Job 状态过滤、Skill 映射和 MR/SHA 解析；
3. 实现 `ai-review` Queue、包含 `skill_key` 的幂等键、最新 SHA 和状态机；
4. 实现 GitLab MR/diff/Note/Discussion/Status Client；
5. 实现受信任 ReviewSkill 注册表，接入统一只读 Agent Executor 和独立 Schema；
6. 实现 `basic_syntax`、`change_summary`，再实现 `functional_review`、`security_review`；
7. 实现单 Skill Finding 校验、指纹去重、评论回写和 `gate_decision`；
8. 实现 CI Gate 只读查询、CI Job 退出码封装和超时 fail-closed；
9. 完成重复 Job Hook、CI Retry、乱序、过期任务、并发 Skill 和 Prompt Injection 测试；
10. 在内部项目先用 ADVISORY 灰度并核对误报率，再将目标 Job 规则切换为 BLOCKING。

## 18. 第一阶段默认决策

| 决策点 | 默认值 |
| --- | --- |
| 触发载体 | GitLab 原生 Job Hook，阻塞型默认 `running` |
| 任务单位 | project + MR + head SHA + skill_key |
| 编排责任 | CI 决定 Job/Stage；HomeOps 每次只执行一个 Skill |
| Review 范围 | 当前 MR 全量有效 diff |
| Draft MR | 可以执行 Review |
| 评论形式 | 每个 Skill 一条独立 Note + 每次 Run 最多 10 条新行内评论 |
| 行内置信度 | 默认至少 0.8，并同时满足严重级别规则 |
| 代码修改 | 禁止 |
| AI 合并门禁 | 阻塞型 Job 开启；FAIL/ERROR/超时默认 fail-closed |
| CI 强制条件 | 阻塞型 Job `allow_failure: false`，项目启用 Pipelines must succeed |
| 功能总结 | ADVISORY，不阻塞 |
| 超大 diff | 明确 PARTIAL，阻塞型 Skill 默认 ERROR |
| 人类 Discussion | 不删除、不自动解决 |
| 模型配置 | 独立于 AI 助手全局 text 模型 |

## 19. 参考资料

- [GitLab Job webhook events](https://docs.gitlab.com/user/project/integrations/webhook_events/#job-events)
- [GitLab Merge request webhook events](https://docs.gitlab.com/user/project/integrations/webhook_events/#merge-request-events)
- [GitLab Merge requests API](https://docs.gitlab.com/api/merge_requests/)
- [GitLab Notes API](https://docs.gitlab.com/api/notes/)
- [GitLab Branches API](https://docs.gitlab.com/api/branches/)
- [GitLab Merge request discussions API](https://docs.gitlab.com/api/discussions/)
- [GitLab Commits API：Commit Status](https://docs.gitlab.com/api/commits/)
- [Claude Code / Agent SDK 接入设计](./claude-code-agent-sdk-design.md)
- [GitLab AI 单元测试生成实现设计](./gitlab-ai-unit-test-generation-design.md)
## 20. 当前实现补充：CI 三阶段编排与独立评论回写接口

### 20.1 CI 三阶段职责边界

CI 流水线把 AI Code Review 拆成三个独立 Stage 编排，HomeOps 只提供对应接口，不在评审任务末尾自动回写评论：

1. **Stage 1（触发分析）**：CI 携带 `Authorization: Api-Key <Key>` 调用 `POST /api/ai-review/runs/` 创建评审任务，接口入库并通过 `transaction.on_commit` 投递 `ai_review.code_review.execute` 返回 202，Celery Worker 异步执行代码检出与 AI 评审并把结果写入 `CodeReviewRun`。
2. **Stage 2（轮询状态/结果）**：CI 调用 `GET /api/ai-review/runs/{id}/`、`GET /api/ai-review/runs/{id}/result/` 或 `GET /api/ai-review/runs/result/?id=` 轮询直到拿到终态结果。
3. **Stage 3（回填评论）**：CI 调用 `POST /api/ai-review/runs/comment/?id=<run_id>` 传入 Run `id`；接口直接同步执行 GitLab 回写并返回回调状态，CI 据此判断本 Stage 成功（`exit 0`）或失败（非零退出码）。

### 20.2 独立回写接口契约

- **路径**：`POST /api/ai-review/runs/comment/?id=<run_id>`（唯一回写接口，只此一个；id 放查询参数中，与 `GET /runs/result/?id=` 一致）。
- **鉴权**：继承 `CodeReviewRunViewSet.permission_classes = [IsAuthenticated]`，支持 `Authorization: Api-Key <Key>` 与 JWT；匿名返回 HTTP 401。
- **请求体**：无需请求体，通过查询参数 `id` 传 Run 主键；后端从数据库读取该 Run 的 `project_id`、`ref`、`sha`、`status`、`summary`、`suggestions`、`findings`，**不新增任何数据库字段或迁移**。
- **响应**：除未认证返回 401 外，已认证调用统一返回 HTTP 200 与统一信封，回调状态位于 `data.status`：
  - 成功：`{"code": 0, "data": {"status": "success", "mr_iid": 7, "posted_findings": 2, "skipped_findings": 0}, "message": "OK"}`
  - 失败：`{"code": 0, "data": {"status": "failed", "reason": "..."}, "message": "OK"}`（`reason` 为稳定英文短句，不含 Token、GitLab 原始响应体或内部堆栈）。
  - 典型 `failed` 场景：id 非正整数、Run 不存在、Run 状态非 `SUCCEEDED`、找不到唯一目标开放 MR、GitLab API 权限不足或调用失败。

### 20.3 执行链路与 MR 定位规则

- 回写属于轻量外部写操作（几十秒以内、仅若干次 GitLab REST 调用），视图 `views.py` 的 `comment` 动作直接同步调用 `services.py` 的 `write_back_review_comments(run)` 返回结果，**不经过 Celery 任务中转，也不占用 Worker 队列**（因此 `tasks.py` 保持纯评审任务、零改动）。
- 运行依赖：Web 进程需具备 `AI_REVIEW_GITLAB_BASE_URL` 与 `AI_REVIEW_GITLAB_BOT_TOKEN` 环境变量（根目录 `.env` 已配置，由 Compose 启动时注入）。
- MR 定位规则：根据 `project_id` + `source_branch=run.ref` 查询开放 MR；优先匹配 `sha == run.sha` 的唯一开放 MR；若 MR 分支在评审后又推了新提交导致 SHA 不同，但当前该源分支只有唯一开放 MR，仍写回该 MR；找不到或候选歧义则返回 `failed`。
- `GitLabClient`（`backend/utils/gitlab.py`）新增只读方法 `list_merge_request_notes(project_id, mr_iid)`（`merge_request.notes.list(iterator=True)` 自动分页），配合已有的 `create_merge_request_note` / `update_merge_request_note` 完成回写。

### 20.4 评论形式与幂等策略（1 条总评 + N 条行内评论，零数据库改动）

评论形式采用「1 条总评价 Note + N 条带行号的问题行内 Discussion」，不依赖数据库记录 note_id，而是借助 GitLab MR 评论里的隐藏 HTML 标记去重（CI 重试 Stage 3 不会刷屏）：

- **总评价（Note）**：正文首行带隐藏标记 `<!-- homeops-ai-review:summary -->`，包含 `## AI Code Review`、总结正文、finding 数量统计和可选的「改进建议」段。回写前调 `list_merge_request_notes` 拉取 MR 全部评论（已实测验证 `GET /notes` 返回列表包含所有 Discussion 内的评论），忽略 `system=True` 的系统评论：
  - 已找到该标记评论 → 调 `update_merge_request_note` 原地更新；
  - 未找到 → 调 `create_merge_request_note` 新建。
- **问题评论（优先行内 Discussion）**：
  - 先调已有的 `get_merge_request(project_id, mr_iid)` 获取当前 MR 最新的 `diff_refs`（`base_sha` / `start_sha` / `head_sha`）。
  - 当 finding 的 `line_start` 为正整数且 `file_path` 非空、`diff_refs` 齐全时，由 `_build_discussion_position` 构造 `position`（`position_type='text'`，`new_path=file_path`，`new_line=line_start`），调用 `GitLabClient.create_merge_request_discussion` 写入行内评论（底层对应 `POST /projects/:id/merge_requests/:iid/discussions`，payload 为 `{"body": ..., "position": ...}`）。
  - 行内评论正文首行带 `<!-- homeops-ai-review:finding:<16位sha256短哈希> -->`（哈希按 `file_path` + 行号 + `message` 计算），正文为 `**#序号 [SEVERITY]** 问题描述` 与可选的建议代码块（用普通 ```` ``` ```` 围栏而非 GitLab ```` ```suggestion ```` 围栏，因为 `suggestion` 字段可能为中文说明文字，避免一键替换误改代码）。
- **兜底降级**：当行号缺失/非正整数、文件路径缺失、`diff_refs` 不全（`_build_discussion_position` 返回 `None`），或 `create_merge_request_discussion` 抛出 `GitLabError`（如 AI 给的行号不在 MR diff 中，GitLab 返回 400），该条自动降级调用 `create_merge_request_note` 发普通评论（正文标注 `文件路径:行号`），记一条英文 WARNING 日志，不影响其余 finding 回写。
- **统计返回**：`status: success` 时 `data` 包含 `mr_iid`、`posted_findings`（新发总数）、`inline_findings`（成功行内评论数）、`fallback_findings`（降级普通评论数）、`skipped_findings`（已存在被跳过数）。
- 单条评论正文上限截断为 60,000 字符；任何无法恢复的异常（如权限 403、MR 详情查询失败）返回 `status: failed` 且不向外抛异常栈。
