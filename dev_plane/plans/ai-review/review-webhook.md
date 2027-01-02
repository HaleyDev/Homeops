# 开发计划：MR 自动代码评审（CI 触发）（review-webhook）

| 项目 | 内容 |
| --- | --- |
| Feature ID | review-webhook（看板名称已由「MR Webhook 自动评审」调整为「MR 自动代码评审（CI 触发）」，ID 不变） |
| 所属模块 | AI Review（backend/ai_review） |
| 状态 / 优先级 | 进行中 / P0（鉴权加固、评论回写已完成；剩工作区挂载与 Beat 定期清理、Commit Status 回写） |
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

## 任务拆解与交付状态

### 已交付任务 1：触发接口鉴权加固（已完成，2027-01-02 核对归档）

`CodeReviewRunViewSet` 已收紧为 `permission_classes = [IsAuthenticated]`（不再是 `AllowAny`），复用全局认证链中的 `UserApiKeyAuthentication`（同时支持 `Authorization: Api-Key` 与登录态 JWT/Session）：

- 匿名访问触发、查询与 `POST /runs/comment/` 均返回 401/403；有效 Api-Key 或登录用户可正常创建与查询。
- CI 侧通过 `HOMEOPS_API_KEY` CI 变量携带 `Authorization: Api-Key` 调用接口。
- 专项测试见 `apps/ai_review/tests/test_code_review.py` 的 `CodeReviewRunAuthTests`（已纳入 35 个测试通过）。

### 剩余任务 2：评审工作区持久化与定期清理（部分完成）

**当前现状（2027-01-02 核对）**：终态即时清理已实现——每次 Run 结束在 `finally` 中调用 `_cleanup_run_workspace`，校验路径必须位于 `AI_REVIEW_WORKSPACE_ROOT` 下（越界拒绝删除并标 `CLEANUP_FAILED`），删除目录后更新 `CodeReviewWorkspace` 为 `CLEANED` 或 `CLEANUP_FAILED`（含 `cleanup_error`）。

**剩余未做**：`/data/ai-review/workspaces` 仍未在 Compose 挂载宿主机卷，且尚未注册 Beat 定期兜底清理任务（清理失败或异常残留目录仍依赖人工处理）。原计划要求如下：

需要做的东西：

- 在 `docker-compose.dev.yml` 与 `docker-compose.yml` 为 `celery-worker` 挂载 `AI_REVIEW_WORKSPACE_ROOT` 对应目录（如 `./docker/ai-review/workspaces:/data/ai-review/workspaces`），并通过环境变量传入 `AI_REVIEW_WORKSPACE_ROOT` / `AI_REVIEW_GITLAB_*` 等配置。
- 新增工作区清理 Celery 任务并注册进 `CELERY_BEAT_SCHEDULE`：按保留期扫描 `ACTIVE` / `CLEANUP_FAILED` 记录删除目录，成功置 `CLEANED`（写 `cleaned_at`），失败置 `CLEANUP_FAILED` 并记录脱敏 `cleanup_error`。
- 清理任务只传记录主键或按保留期参数批量执行，删除前校验路径必须位于 `AI_REVIEW_WORKSPACE_ROOT` 之下，防止误删。
- 补充清理成功、目录不存在幂等、路径越界拒绝与失败重试测试。

**交付内容**：工作区持久化挂载、Beat 清理任务与调度配置、单元测试。

### 已交付任务 3：评审评论回写 MR（已完成，2027-01-02 核对归档）

`services/review_comments.py` 的 `write_back_review_comments` 与 `POST /api/ai-review/runs/comment/` 接口已落地，外部 CI `code-review:comment` Job（`when: always`）负责调用回写：

- **总结评论**：用 HTML 注释 marker `<!-- homeops-ai-review:summary -->` 定位并原地更新/新建，附 `评审提交：<sha12>`。
- **问题评论**：支持基于 `diff_refs` 的 `position` 行内 Discussion 回写，失败降级为普通 MR Note；带 `<!-- homeops-ai-review:finding:... -->` 标记。
- **覆盖与防过期**：每轮成功回写先清理上一轮本系统问题评论再写本轮（不动人工评论）；MR head SHA 已前进时跳过过期 Run 回写（详见文末「已交付修正」章节）。

### 剩余任务 4：Commit Status 回写与设计文档收尾（部分完成）

**当前现状（2027-01-02 核对）**：CI 合并门禁部分已完成——`.gitlab-ci.yml` 已引入外部模板并开启 `REVIEW_GATE: "true"`（目标分支 `main`/`dev` 的 MR 流水线执行 review-trigger → review-query → review-comment 三阶段；评审非 SUCCEEDED 或存在 `REVIEW_BLOCK_SEVERITIES` 默认 critical/high 问题时 `code-review:query` 非零退出，配合项目「Pipelines must succeed」阻塞合并；`code-review:comment` 配 `when: always` 确保门禁未过也先回写意见）。

**剩余未做**：`GitLabClient.set_commit_status` 尚未在评审生命周期中调用（`ai_review` 后端尚无 Commit Status 回写）；Obsidian 设计文档部分过时描述仍待核对回填。

原计划要求（保留参考）：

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

## 已交付修正：MR 评论按轮覆盖与过期 Run 防回写（2027-01-02）

针对「MR 未合并继续提交后仍看到旧评审消息」的修复（代码已落地并通过 `apps.ai_review` 35 个测试）：

- **问题评论按轮覆盖**：每次成功回写时，先原地更新/新建总结 Note，再删除本系统之前发的所有问题评论（普通 Note 走 `delete_merge_request_note`，行内 Discussion 内的评论走 `delete_merge_request_discussion_note`），最后按本轮 `findings` 重新写入；只对同一轮内重复指纹去重。只删带 `<!-- homeops-ai-review:finding:` 标记的非系统评论，人工评论/系统评论不动；单条删除失败记英文 warning 继续处理。返回值新增 `deleted_findings`。
- **过期 Run 防覆盖**：回写前先查 MR 详情，若当前 MR head `sha` 与 `run.sha` 不一致，直接跳过所有评论写入与删除，返回 `status='success', skipped=True, reason='Merge request head has advanced.'`（返回 `success` 是为了兼容外部 CI 脚本 `status != 'success'` 判失败的逻辑，不让已被新提交取代的旧流水线 comment Job 报错）。总结正文新增 `评审提交：`<sha12>` 便于核对版本。
- `GitLabClient` 新增 `delete_merge_request_note`、`list_merge_request_discussions`、`delete_merge_request_discussion_note` 三个方法，无新增表、迁移、接口或依赖。
