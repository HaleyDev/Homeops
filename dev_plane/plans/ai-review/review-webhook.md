# 开发计划：MR 自动代码评审（CI 触发）（review-webhook）

| 项目 | 内容 |
| --- | --- |
| Feature ID | review-webhook（看板名称已由「MR Webhook 自动评审」调整为「MR 自动代码评审（CI 触发）」，ID 不变） |
| 所属模块 | AI Review（backend/ai_review） |
| 状态 / 优先级 | 进行中 / P0 |
| 里程碑 | M3：2026-11-15 ~ 2026-12-20 |
| 涉及范围 | 后端 Django + Celery、GitLab MR Note / Commit Status、CI 流水线触发与门禁 |

## 关联设计文档

- 主契约：[GitLab AI Code Review 设计](obsidian://open?vault=notes&file=homeops/ai-review/gitlab-ai-code-review-design)（注意：原文中 Job Hook 触发、五模型和独立 `ai-review` 队列的描述已被下述实际方案取代，设计文档同步列入剩余收尾）
- Agent 执行：[Claude Code Agent SDK 设计](obsidian://open?vault=notes&file=homeops/ai-review/claude-code-agent-sdk-design)
- Client 扩展规范：[GitLab Common Client 设计](obsidian://open?vault=notes&file=homeops/ai-review/gitlab-common-client-design)
- 异步任务约定：[Celery 使用指南](obsidian://open?vault=notes&file=homeops/engineering-guides/celery-usage-guide)
- 触发接口鉴权方案：[API Key 鉴权设计](obsidian://open?vault=notes&file=homeops/accounts-auth/api-key-auth-design)

## 已确认的方案变更（覆盖旧设计）

1. **触发方式改为 CI 直调 REST**：不再使用 GitLab 原生 Job Hook（`POST /api/ai-review/webhooks/gitlab/job/` 已删除），由 CI 流水线直接调用 `POST /api/ai-review/runs/` 创建评审任务。
2. **复用现有 Celery 队列与 Worker**：不拆分独立 `ai-review` 队列和专用 Worker，评审任务投递到默认 `celery` 队列，由现有 `celery-worker`（`--queues=celery,knowledge`）统一消费。
3. **采用精简双表模型**：落库模型为 `CodeReviewRun` + `CodeReviewWorkspace`，不引入旧设计中的 `AutomationRun` / `WebhookEvent` / `CIJobReviewRule` 等五表结构；评审执行使用 `ClaudeCodeExecutor` 内置通用评审 Schema（`skill_name=None`），暂不拆四个独立 ReviewSkill。

## 已完成（不再列入待办）

- **模型与迁移**：`CodeReviewRun`（含 `project_id`/`ref`/`sha`/`checkout_sha`/`commit_message`/`commit_author`、Celery 任务 ID、结构化结果与状态机 `PENDING → RUNNING → SUCCEEDED/FAILED`）与 `CodeReviewWorkspace`（OneToOne `PROTECT` 关联，记录路径与 ACTIVE/CLEANED/CLEANUP_FAILED 状态）迁移 `0001_initial` 已生成并应用。
- **HTTP 接口（`CodeReviewRunViewSet`）**：
  - `POST /api/ai-review/runs/`：接收 6 个 GitLab 上下文字段，事务内建 Run，`transaction.on_commit` 投递 Celery，返回 202。
  - `GET /api/ai-review/runs/`、`GET /api/ai-review/runs/{id}/`：任务列表（`-created_at` 排序）与单条状态详情。
  - `GET /api/ai-review/runs/{id}/result/` 与 `GET /api/ai-review/runs/result/?id=<run_id>`：两种形式的评审结果查询（后者供只持有 run id 的 CI 场景使用）。
- **Celery 异步评审链路（`execute_code_review`）**：
  - `_claim_run` 基于 `select_for_update()` 原子认领，防重复投递重复执行；投递失败回写 `FAILED`。
  - 创建独立工作区并登记 `CodeReviewWorkspace`（DB 写入失败补偿删目录）；使用 GitLab Client 按 `sha` detached checkout，并匹配同分支、同 SHA 的唯一打开 MR 解析 `base_sha` 生成 diff（含 `--find-renames`），空 diff 直接成功返回。
  - 复用 `system_setting` 中 `SelectionCategory.CODE` 模型配置构造 `ClaudeCodeExecutor` 执行只读评审，校验结构化输出后写入 `summary`/`suggestions`/`findings`；异常按类型写入脱敏英文 `error_message`，不泄露凭证与内部栈。
  - 后端镜像已安装 `git`；`ai_review` 现有 11 个单元测试全部通过。
- **前端只读看板**：CI 中心「AI Code Review」页面（5 秒轮询列表 + 结果弹窗 + 中英文案）已完成，见看板 `review-frontend`（已完成 Feature，不另建计划文档）。
- **GitLab Client 基础方法**：仓库检出、MR 查询/列表、MR diff、MR Note 创建/更新、Commit Status 设置已在 `backend/utils/gitlab.py` 就绪（`review-gitlab-client` 已 `done`）。

## 剩余任务拆解

### 剩余任务 1：触发接口鉴权加固（替换临时 AllowAny）

**现在要做什么**：当前 `CodeReviewRunViewSet` 为 `AllowAny`，匿名请求即可触发高成本 AI 评审；接入 API Key 鉴权后收紧为认证调用。

需要做的东西：

- 依赖 `accounts-api-key` 子项落地后，将 `ai_review` 评审触发/查询接口的鉴权切换为 `UserApiKeyAuthentication`（或限定 CI 所需的权限类），避免匿名触发。
- CI 侧调用 `POST /api/ai-review/runs/` 与 `GET .../result/?id=` 时携带 `Authorization: Api-Key <key>`（明文仅存 GitLab CI 变量）。
- 补充匿名/错误 Key 返回 401、有效 Key 正常创建与查询的接口测试。

**交付内容**：`ai_review` 接口鉴权收紧与测试通过；CI 调用示例更新。

### 剩余任务 2：评审工作区持久化与定期清理

**现在要做什么**：`CodeReviewWorkspace` 目前只有记录没有清理执行器，且 `/data/ai-review/workspaces` 未挂载宿主机卷，容器重建后目录与数据库记录不一致。

需要做的东西：

- 在 `docker-compose.dev.yml` 与 `docker-compose.yml` 为 `celery-worker` 挂载 `AI_REVIEW_WORKSPACE_ROOT` 对应目录（如 `./docker/ai-review/workspaces:/data/ai-review/workspaces`），并通过环境变量传入 `AI_REVIEW_WORKSPACE_ROOT` / `AI_REVIEW_GITLAB_*` 等配置。
- 新增工作区清理 Celery 任务并注册进 `CELERY_BEAT_SCHEDULE`：按保留期扫描 `ACTIVE` / `CLEANUP_FAILED` 记录删除目录，成功置 `CLEANED`（写 `cleaned_at`），失败置 `CLEANUP_FAILED` 并记录脱敏 `cleanup_error`。
- 清理任务只传记录主键或按保留期参数批量执行，删除前校验路径必须位于 `AI_REVIEW_WORKSPACE_ROOT` 之下，防止误删。
- 补充清理成功、目录不存在幂等、路径越界拒绝与失败重试测试。

**交付内容**：工作区持久化挂载、Beat 清理任务与调度配置、单元测试。

### 剩余任务 3：评审评论回写 MR

**现在要做什么**：评审成功后把结果写回对应 MR，重复触发更新已有评论而非刷屏。

需要做的东西：

- 在 `execute_code_review` 终态阶段（或发布步骤）调用已就绪的 `create_merge_request_note` / `update_merge_request_note`：使用 HTML 注释 marker 定位本系统评论，查找已有 Note 则更新，否则新建（Client 层 marker 匹配封装在业务侧实现）。
- 行内 Discussion 回写（如需）：GitLab Client 新增 MR Discussion 创建方法与 `list_merge_request_diffs()`，基于 `diff_refs` 的 `position` 定位，注意 `new_line` / `old_line` 互斥；首版行内条数设上限，其余汇总进主评论。
- 保护规则：回写前复核 MR 当前 head SHA 仍为本次评审 `sha`，旧 SHA 晚完成的 Run 不回写；评论正文与日志不泄露 Bot Token。

**交付内容**：MR 评论发布模块、（按需）Client Discussion 扩展、发布与防重复/防过期回写测试。

### 剩余任务 4：Commit Status、CI 门禁与设计文档同步

**现在要做什么**：让 CI 能感知评审结论并阻塞不合格 MR 合并，同时把设计文档更新为当前真实架构。

需要做的东西：

- Commit Status 回写：复用 `GitLabClient.set_commit_status`（context 如 `ai/review`），Run 开始置 `running`、成功按评审结论映射 `success` / `failed`、异常置 `failed`，`target_url` 指向评审结果页。
- CI 接入与合并门禁：在项目 `.gitlab-ci.yml` 或消费方 CI 模板提供评审 Job 样例（创建 Run 202 → 轮询 `GET /runs/result/?id=` 或 Commit Status → 按状态与严重级别决定 Job 退出码，`allow_failure: false`）；提示 Maintainer 开启「Pipelines must succeed」。若需要独立 `/ci-jobs/.../gate/` 鉴权查询接口，先更新设计文档确认契约再实现。
- 设计文档同步：更新 `homeops/ai-review/gitlab-ai-code-review-design`（Obsidian 笔记），将 Job Hook 触发、五模型、独立 `ai-review` 队列、旧接口路径（`/api/v1/`）等过时描述改为当前 CI REST 触发、双表模型、默认队列与 `/api/ai-review/runs/` 接口契约。

**交付内容**：Commit Status 回写、CI 评审 Job 配置样例与门禁说明、同步后的设计文档、fail closed 测试。

## 验收标准

- CI 携带有效凭证调用创建接口返回 202，Web 进程不执行 AI 推理，匿名调用返回 401/403。
- 同一 Run 重复投递只执行一次；评审结果可通过路径或 `?id=` 两种接口查到；MR Note / Commit Status 不重复刷屏、不回写过期 SHA 结果。
- 终态工作区可被 Beat 定期回收，`CodeReviewWorkspace` 状态与实际目录一致，目录挂载持久化不随容器重建丢失。
- GitLab Bot Token、LLM Key 不出现在数据库明文、日志、MR 评论或仓库中。
