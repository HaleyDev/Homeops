# 开发计划：CI/CD 流水线（infra-cicd）

| 项目 | 内容 |
| --- | --- |
| Feature ID | infra-cicd |
| 所属模块 | 基础设施 |
| 状态 / 优先级 | 进行中 / P1 |
| 里程碑 | M1：2026-09-01 ~ 2026-10-09（延续至今） |
| 涉及范围 | `.gitlab-ci.yml`、Makefile、Docker 构建与质量门禁 |

## 关联设计文档

- AI 评审门禁契约：[GitLab AI Code Review 设计](obsidian://open?vault=notes&file=homeops/ai-review/gitlab-ai-code-review-design)（第 5、11、12 节）
- 实施协同：[review-webhook 计划](../ai-review/review-webhook.md)

## 现在要做什么

在既有构建流水线基础上补齐质量门禁：接入 AI Review 的评审 Job 与门禁轮询，并把前端类型检查/构建纳入 CI。

## 需要做哪些东西

1. **AI Review 门禁接入（已完成，2027-01-02 核对）**：`.gitlab-ci.yml` 引入 `ci/gitlab-ci-common` 的 `/templates/code-review.yml`，MR 流水线执行触发/查询/评论回写三阶段；鉴权实际使用 `HOMEOPS_API_KEY`（`Authorization: Api-Key`），`REVIEW_GATE: "true"` 下评审失败或存在阻塞级问题即 query Job 非零退出（`features.json` 对应子项已改 `done`）。
2. **前端质量门禁（未开始）**：CI 增加 `pnpm typecheck` 与 `pnpm build` 阶段，与后端测试并列。
3. **合并保护配套**：维护者侧开启「Pipelines must succeed」的操作说明，与 AI 评审 Commit Status 配合生效。
4. **镜像与缓存**：确认 pnpm/pip 缓存与镜像 tag 规则在新 Job 下仍然有效。

## 交付内容

- 更新后的 `.gitlab-ci.yml`、门禁轮询脚本/样例、维护者配置说明。
- 一次真实 MR 上「评审 FAIL → 流水线失败 → 无法合并」的验证记录。

## 验收标准

- 评审失败或门禁服务异常时合并被阻塞（fail closed）。
- 前端类型错误会在 CI 阶段被拦截。
