# 开发计划：AI 生成单元测试（review-unit-test）

| 项目 | 内容 |
| --- | --- |
| Feature ID | review-unit-test |
| 所属模块 | AI Review（与 Code Review 共享 GitLab 触发、Run 状态机和发布基础） |
| 状态 / 优先级 | 未开始 / P1 |
| 里程碑 | M3：2026-11-15 ~ 2026-12-20 |
| 前置条件 | 评审基础链路已落地（`POST /api/ai-review/runs/` 触发、Celery 异步执行、`CodeReviewRun` 模型）；[review-webhook](review-webhook.md) 剩余鉴权与发布回写能力按后续任务补齐 |

## 关联设计文档

- 主契约：[GitLab AI Unit Test Generation 设计](obsidian://open?vault=notes&file=homeops/ai-review/gitlab-ai-unit-test-generation-design)
- Agent 执行：[Claude Code Agent SDK 设计](obsidian://open?vault=notes&file=homeops/ai-review/claude-code-agent-sdk-design)
- 共享触发与 Run 模型：[GitLab AI Code Review 设计](obsidian://open?vault=notes&file=homeops/ai-review/gitlab-ai-code-review-design)

## 现在要做什么

在 MR 流水线中新增 `test_generation` 类型：AI 为目标变更生成单元测试，在干净工作区实际执行，修复通过后推送独立测试分支并创建测试 MR；测试失败或存在误报时正确终止并写回原因。

## 需要做哪些东西

1. **任务子模块**：`ai_review.test_generation` 包，入口只接收 `run_id`；`TestProfile` 首版仅 `python_pytest`，Python 版本固定 3.14。
2. **基线与生成**：目标分支安装依赖并运行基线测试；按变更函数/类规划用例，写入限定测试目录；最多 2 轮失败修复，仍失败按 Run/PARTIAL/FAILED 分类。
3. **结果校验**：校验测试文件 diff 范围、导入与断言有效性；禁止修改被测业务代码；统计新增用例数与执行结果。
4. **发布链路**：推送 `ai/tests/...` 分支、创建测试 MR、Commit Status context `ai/unit-tests`；保留测试执行摘要与分支名到 Run。
5. **防循环**：Bot 生成的测试 MR 不得再次触发新的测试生成 Job（CI rules + 服务端来源校验）。
6. **审计与密钥**：运行记录可追踪；GitLab/LLM 密钥只走环境变量。

## 交付内容

- 测试生成任务、pytest 执行与修复循环、测试分支 + MR 发布能力。
- 单元测试与联调记录：生成测试可独立复跑；生成失败时不创建半成品 MR。

## 验收标准

- 生成的测试在干净环境可重复执行，结果真实可信。
- 基线失败、生成失败、执行失败三种情况状态与回写原因明确区分。
- 不会因测试 MR 递归触发生成任务。
