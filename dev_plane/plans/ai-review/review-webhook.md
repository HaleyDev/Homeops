# 开发计划：GitLab Webhook 触发评审（review-webhook）

| 项目 | 内容 |
| --- | --- |
| Feature ID | review-webhook |
| 所属模块 | AI Review（backend/ai_review，当前 Django app 为空骨架） |
| 状态 / 优先级 | 进行中 / P0 |
| 里程碑 | M3：2026-11-15 ~ 2026-12-20 |
| 涉及范围 | 后端 Django + Celery、GitLab Job Hook / MR / Commit Status、项目 CI |
| 前置条件 | GitLab 公共 Client 已完成（`backend/utils/gitlab.py`）：仓库检出、MR 查询/列表、Note 创建/更新、Commit Status |

## 关联设计文档

- 主契约：[GitLab AI Code Review 设计](../../../docs/ai-review/gitlab-ai-code-review-design.md)（接口、模型、状态机、门禁、回写、验收均以此为准）
- Agent 执行：[Claude Code Agent SDK 设计](../../../docs/ai-review/claude-code-agent-sdk-design.md)
- Client 扩展规范：[GitLab Common Client 设计](../../../docs/ai-review/gitlab-common-client-design.md)
- 异步任务约定：[Celery 使用指南](../../../docs/celery-usage-guide.md)

## 现在要做什么

把 `ai_review` 从空骨架落地为可用链路：**GitLab CI 中的评审 Job 通过 Job Hook 触发 HomeOps，HomeOps 在独立 Celery 队列异步执行评审 Skill，结果回写 MR 评论和 Commit Status，最后由 CI 门禁查询接口决定 Job 退出码。**

每次触发只执行一个 Skill，多 Skill 编排由 CI 负责。Web 请求不做耗时 AI 操作，评审全程异步；技术失败一律 fail closed。

## 任务拆解

### 任务 1：Job Hook Webhook 接口（当前第一优先级）

**现在要做什么**：新增 `POST /api/ai-review/webhooks/gitlab/job/`，完成请求校验、事件去重、入库和事务提交后投递，立即返回 202。

需要做的东西：

- 数据模型与迁移：`GitLabProjectConfig`、`CIJobReviewRule`、`WebhookEvent`、`AutomationRun`、`ReviewFinding`，含幂等唯一约束 `(project, run_type, mr_iid, head_sha, skill_key)`。
- Webhook 视图：`X-Gitlab-Token` 静态 Secret 校验；`X-Gitlab-Event-UUID` 唯一去重；只接受 `Job Hook` + `object_kind=build`；非 running 状态只记日志不创建 Run；按项目 + Job 名映射到 Skill，支持 `test_generation`。
- 配置项：settings 增加 `AI_REVIEW_GITLAB_BASE_URL`、`AI_REVIEW_GITLAB_BOT_TOKEN`、`AI_REVIEW_GITLAB_WEBHOOK_SECRET`、任务时限等环境变量，密钥只进环境变量。
- 投递：`transaction.on_commit` 后只把 `event_id` 传给 Celery 任务。
- 测试：错误 Secret、重复 UUID、非 running、未映射 Job、已禁用项目等边界。

**交付内容**：接口可访问并符合设计第 5 节行为约定、迁移文件、Webhook 单元测试通过。

### 任务 2：Celery 异步评审任务

**现在要做什么**：在独立 `ai-review` 队列中完成 MR 解析、代码准备、Skill 执行、结果校验的完整状态机。

需要做的东西：

- 独立队列与 Worker：compose 增加 `celery-ai-review` 服务（`--queues=ai-review`），任务注册与超时配置。
- `process_event(event_id)` 任务：通过公共 Client 按 `ref_name` 找唯一打开的 MR，校验 `Job SHA == MR head SHA`；找不到/多匹配/SHA 不符按设计忽略或置 STALE。
- Run 状态机：`QUEUED → RUNNING → SUCCEEDED/FAILED`，步骤 PREPARE / EXECUTE_SKILL / VALIDATE / DECIDE_GATE / PUBLISH / FINALIZE，全部终态清理工作目录。
- 四个内置 ReviewSkill 注册表：`basic_syntax`、`change_summary`、`functional_review`、`security_review`（阻塞规则、严重级别映射见设计第 6 节）。
- Agent 执行器：按 Claude Agent SDK 设计接入，支持独立模型配置，不依赖对话页运行时配置。
- 结果处理：按 Skill Schema 校验、finding 指纹去重、PARTIAL / STALE 处理；技术异常写 `FAILED + ERROR`，不得伪造通过。
- GitLabClient 扩展：按需补 `list_merge_request_diffs()`（获取 MR diff 版本），扩展方法须与 MR Note / Commit Status 处于同一权限边界。

**交付内容**：独立 Worker 可运行、Skill 注册表与 Agent 执行器、Run/状态机实现、覆盖成功与失败路径的测试。

### 任务 3：评审评论回写 MR

**现在要做什么**：评审完成后把结果写回 MR，支持重复触发更新而非刷屏。

需要做的东西：

- MR Note：每个 Skill 一条独立 Note，HTML 注释 marker 定位，保存 `note_id` 后支持更新；行内问题最多 10 条，其余汇总。
- 行内 Discussion：Client 需新增 MR Discussion 创建方法，使用 `diff_refs` 的 `position` 定位，注意 `new_line` / `old_line` 互斥。
- 保护规则：旧 SHA 的晚完成 Run 不回写；指纹去重，同一 Skill 重跑不产生重复行内评论。

**交付内容**：评论发布模块、Client Discussion 扩展、发布与重复发布测试。

### 任务 4：Commit Status + CI 退出码合并门禁

**现在要做什么**：实现权威门禁查询接口与 Commit Status，让 CI 能 fail closed 地阻塞合并。

需要做的东西：

- 门禁计算：BLOCKING 模式下高置信（≥0.8）BLOCKER/MAJOR → FAIL；技术失败/PARTIAL → ERROR；ADVISORY 永不阻塞。
- 接口：`GET /api/ai-review/ci-jobs/{ci_job_id}/gate/`，使用 GitLab CI OIDC ID Token 验签并逐字段核对 project / pipeline / job / ref / sha，防止跨项目枚举。
- Commit Status：context 为 `ai/review/<skill_key>`，终态映射 success / failed。
- CI 侧配套：提供评审 Job + 门禁轮询的 `.gitlab-ci.yml` 样例与退出码脚本说明；`allow_failure: false`；提示 Maintainer 开启「Pipelines must succeed」，仅靠 Commit Status 不阻塞合并。
- 管理接口（设计第 13 节随本任务落地）：项目配置、Job Rule、Run 查询与重试，均仅超级管理员。

**交付内容**：门禁接口与鉴权、Commit Status 回写、CI 配置样例与操作文档、fail closed 测试。

## 交付物汇总

1. `ai_review` 五个模型 + 迁移、Webhook / 门禁 / 管理三类接口。
2. 独立 `ai-review` Celery Worker、四个内置 Skill、Agent 执行器与结果校验。
3. MR Note / 行内 Discussion / Commit Status 回写能力及 Client 必要扩展。
4. 单元测试与关键链路联调记录：Webhook 重复投递不重复执行、评审失败 CI 非零退出、MR head 移动旧结果不回写。

## 验收标准（对齐设计第 16 节）

- 已评审且 FAIL 的 MR 不能被 CI 门禁放行；技术失败不得误判为评审通过。
- Web 进程不执行耗时 AI 工作；同一 Skill + 同一 MR Head 重复投递只有一个有效 Run。
- GitLab Token、LLM Key 不出现在数据库明文、日志或仓库中。

## 实施顺序

任务 1（Webhook）→ 任务 2（异步评审）→ 任务 3（评论回写）→ 任务 4（门禁合并）。任务 4 的 CI 接入与 [CI/CD 流水线计划](../infra/infra-cicd.md) 协同。
