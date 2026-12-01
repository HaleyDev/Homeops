# GitLab AI 单元测试生成实现设计

> 文档状态：设计方案，尚未实施  
> 范围：目标分支为 `dev` 的 GitLab Merge Request 创建或有新代码时，由 HomeOps 调用 Claude Agent SDK 生成并执行单元测试，通过独立测试 MR 回流代码。  
> 前置能力：[Claude Code / Agent SDK 接入设计](./claude-code-agent-sdk-design.md)  
> 共享基础：[GitLab AI Code Review 实现设计](./gitlab-ai-code-review-design.md)

## 1. 背景与最终建议

第二阶段目标不是“让模型写几个测试文件”，而是建立可验证、可审计、不会直接污染业务分支的测试代码闭环：

1. 目标为 `dev` 的 MR 创建或有新代码时触发；
2. 基于原 MR 的精确 head SHA 生成测试；
3. 先运行基线测试，再生成和验证新测试；
4. Agent 只能新增允许的测试文件，不能修改生产代码；
5. 测试必须真实执行且有证据表明新增测试被收集和运行；
6. 使用独立测试分支和测试 MR，不直接推送 feature 或 `dev`；
7. 测试 MR 目标为原 feature 分支，使测试最终随原业务 MR 一起进入 `dev`；
8. 第一阶段不自动合并测试 MR，也不将 AI 生成过程设为强制合并门禁。

默认采用**合并前预生成**，而不是等业务代码已经进入 `dev` 后再补测试。

## 2. 关键决策

| 决策点 | 第一阶段决策 |
| --- | --- |
| 触发条件 | `target_branch=dev` 的 MR `open/reopen` 或代码型 `update` |
| 应用归属 | 与 AI Review 同属唯一 `ai_review` Django App，本功能位于 `test_generation` 子模块 |
| 与 AI Review 的关系 | 共享基础设施，独立队列、独立 Run，可并行执行，不等待 Review 完成 |
| 代码基线 | 原 MR 精确 `head_sha` |
| 支持范围 | 同 GitLab 项目内 MR，首期不支持 Fork 跨项目 MR |
| 语言框架 | 首版只开放显式配置的 `python_pytest` TestProfile，其他框架后续扩展 |
| 文件权限 | 只新增测试目录内的新文件，不修改或删除已有测试 |
| 生产代码修复 | 禁止；发现生产缺陷只报告 |
| 测试修复轮次 | 最多 2 轮，仅修复新生成的测试 |
| 代码回流 | `ai/tests/...` 分支创建测试 MR，目标为原 feature 分支 |
| 自动合并 | 禁止，必须人工 Review 并通过正常 GitLab CI |
| 合并门禁 | 第一阶段非阻塞 |

本功能不是独立 Django App。它与 Code Review 共用 `ai_review` App 的 Webhook、GitLab Client、Agent Executor、项目配置、AutomationRun、工作区和管理 API；自身只实现 `ai_review/test_generation/` 下的测试生成编排、TestProfile、测试报告/diff 校验和回写逻辑。

## 3. 功能范围与非目标

### 3.1 第一阶段包含

- 项目级启用、TestProfile 和测试目录配置；
- MR 事件自动触发、最新 SHA 去重和过期任务抑制；
- 基线测试和依赖环境检查；
- Claude Agent 生成测试；
- 新测试执行、失败分类和有限修复；
- 最终 diff、测试报告和文件数量校验；
- 测试分支、Commit、测试 MR 和原 MR Note；
- `ai/unit-tests` Commit Status；
- 运行记录、测试文件清单、测试结果和 MR 链接审计；
- 防 Bot 循环和人工重试。

### 3.2 第一阶段不包含

- 自动修改生产代码让测试通过；
- 自动更新依赖、Lock 文件、CI 配置和测试框架；
- 自动删除失败测试、放宽断言或批量更新快照；
- 自动追求固定覆盖率百分比；
- 自动合并测试 MR 或业务 MR；
- 任意语言自动识别和任意命令执行；
- Fork 仓库、跨项目 MR 和 monorepo 多框架自动编排；
- 用 Agent 自报成功代替测试进程与 GitLab CI。

## 4. 目标架构

```text
GitLab Merge Request Hook
  │
  ▼
共享 Webhook 接收入库
  │ target_branch=dev、项目启用、真实代码变化
  ▼
AutomationRun(run_type=UNIT_TEST)
  │
  ▼
Celery Queue: ai-test
  │
  ▼
Unit Test Orchestrator
  ├─ 重新读取 MR，校验状态和 head_sha
  ├─ 创建当前 Run 专属可写工作区
  ├─ 按 TestProfile 准备受控测试环境
  ├─ 执行基线测试并保存报告
  ├─ 调用 unit_test_writer Agent Profile
  ├─ 执行新增测试，最多进行 2 轮测试修复
  ├─ 校验测试报告和最终 Git diff
  └─ 再次校验原 MR head_sha
       │
       ▼
GitLab Test Bot
  ├─ 推送 ai/tests/mr-<iid>-<short_sha>
  ├─ 创建测试 MR → 原 feature 分支
  ├─ 在原 MR 创建或更新测试生成 Note
  └─ 更新 ai/unit-tests Commit Status
```

AI Review 使用 `ai-review` Queue 和只读 Worker；单元测试生成使用 `ai-test` Queue 和可写 Worker。长时间测试不能阻塞 Review，也不能占用知识库等现有队列。

## 5. 分支与 MR 策略

假设原业务 MR：

```text
feature/order → dev
head_sha: a1b2c3d...
```

生成测试分支：

```text
ai/tests/mr-123-a1b2c3d
```

创建测试 MR：

```text
ai/tests/mr-123-a1b2c3d → feature/order
```

测试 MR 合并后：

```text
feature/order 现在包含业务代码和测试代码
feature/order → dev 原 MR 自动包含这些测试
```

约束：

- 测试分支必须从原 MR 的精确 head SHA 创建；
- 不直接 push 到 `feature/order` 或 `dev`；
- 测试 MR 必须关联原 MR，并列出 Run ID、生成文件和测试结果；
- 测试 MR 不自动合并；
- 测试 MR 合并后仍需通过原业务 MR 的最终人工 Review 和正常 CI；
- 如果原 MR 已关闭或合并，当前预生成 Run 标记 STALE，不自动改变为其他分支策略。

## 6. 项目配置扩展

在共享 `GitLabProjectConfig` 上增加：

| 字段 | 说明 |
| --- | --- |
| `unit_test_enabled` | 是否启用单测生成 |
| `test_profile` | 首版固定为 `python_pytest`，未配置则不触发 |
| `test_paths` | 允许新增测试文件的目录列表 |
| `production_paths` | 需要分析的生产代码目录，可为空表示按 diff 判断 |
| `baseline_command` | 管理员配置的固定基线测试命令标识 |
| `verification_command` | 管理员配置的固定测试验证命令标识 |
| `max_generated_files` | 最大新增测试文件数，默认 10 |
| `max_generated_lines` | 最大新增测试行数，默认 2000 |
| `max_repair_rounds` | 测试修复轮次，默认 2 |
| `coverage_enabled` | 是否收集覆盖率，首期只作展示 |
| `test_timeout_seconds` | 单次测试命令超时 |
| `test_credential_reference` | Test Bot 凭据引用，不保存明文 Token |

`baseline_command` 和 `verification_command` 不是 Webhook 或模型可覆盖的字符串。实现上应映射到服务端预定义的 TestProfile 命令模板，参数只能使用经过校验的工作区和测试路径。

### 6.1 `python_pytest` TestProfile

首版 Profile 负责：

- 确认 Python 和项目测试依赖已准备；
- 运行固定 pytest 基线命令；
- 生成 JUnit XML 到工作区外的当前 Run `reports/` 目录；
- 运行新增测试及相关回归测试；
- 解析测试收集数量、通过、失败、错误和跳过数量；
- 可选生成覆盖率报告；
- 校验新增文件符合配置的 Python 测试命名规则。

依赖安装由外层受控环境准备步骤完成，不交给 Agent 自由执行。依赖无法准备时以 `ENVIRONMENT_ERROR` 终止，不进入代码生成。

## 7. 数据模型

### 7.1 复用共享模型

复用 Review 文档定义的：

- `GitLabProjectConfig`；
- `WebhookEvent`；
- `AutomationRun`。

Unit Test Run 使用：

```text
run_type = UNIT_TEST
skill_key = unit_test_generation  # 共享 AutomationRun 的保留任务键
UNIQUE(project, run_type, mr_iid, head_sha, skill_key)
```

同一 SHA 的重试更新原 Run，不重复创建。

### 7.2 `TestGenerationResult`

| 字段 | 说明 |
| --- | --- |
| `run` | OneToOne 关联 AutomationRun |
| `source_head_sha` | 测试分支的代码基线 |
| `source_change_fingerprint` | 当前 MR 生产代码变更指纹，用于防循环 |
| `baseline_status` | 基线测试状态和摘要 |
| `generation_status` | 生成结果分类 |
| `generated_files` | 最终新增测试文件列表 |
| `tests_added` | 实际收集到的新增测试数量 |
| `test_report_summary` | 通过、失败、错误、跳过和耗时 |
| `coverage_before` / `coverage_after` | 可选覆盖率信息 |
| `test_branch` | 测试分支名 |
| `test_mr_iid` / `test_mr_web_url` | 测试 MR 信息 |
| `original_mr_note_id` | 原 MR 中 Bot Note ID |
| `repair_rounds` | 实际修复轮次 |
| `failure_details` | 脱敏后的失败摘要 |

生成文件列表和测试报告摘要以最终磁盘与报告解析结果为准，不使用 Agent 自报值覆盖。

## 8. 触发规则

| MR 事件 | 条件 | 处理 |
| --- | --- | --- |
| `open` | target 为 `dev`、项目启用、TestProfile 完整 | 创建 UnitTestRun |
| `reopen` | 同上 | 创建 UnitTestRun |
| `update` | 存在 `oldrev`，且不是可忽略的 Bot 测试回流 | 创建 UnitTestRun |
| `update` | 标题、描述、Label、Reviewer 或自动合并状态变化 | 忽略 |
| `close/merge` | 任意 | 不创建新 Run，未完成任务最终标记 STALE/CANCELED |
| 测试 MR 自身事件 | source branch 以 `ai/tests/` 开头 | 不触发新的单测生成 |
| Bot 测试回流到原 MR | 仅测试文件变化且生产代码指纹未变 | 忽略 |

其他规则：

- Draft MR 默认也生成测试，尽早提供反馈；
- 项目未启用、非同项目 MR、无 TestProfile 时记录忽略原因；
- 同一 head SHA 已有成功结果时直接复用状态，不重复生成；
- 与 Review 共用 Webhook 基础设施，但 Review 使用原生 Job Hook，单测生成使用 Merge Request Hook；
- 手动重试仍需使用当前 MR head，并遵循相同唯一约束。

## 9. 调度与过期控制

单元测试生成与 Review 使用相同的 HTTP 异步原则，这与是否构成合并门禁无关：Webhook View 只创建 `AutomationRun(UNIT_TEST)` 并投递 `ai-test` Queue，随后立即返回 `202`。Django 请求进程不得执行依赖安装、基线测试、Agent、测试命令、Git Push 或等待 MR 创建。

以下工作全部在独立 Unit Test Celery Worker 中完成：

```text
MR 预检查 → 工作区 → 基线测试 → Agent 生成 → 测试验证
→ diff/报告检查 → 最新 SHA 复查 → Git Push → 创建测试 MR
→ 原 MR Note / Commit Status → Run 终态与清理
```

Agent 运行结束不是任务结束。Worker 内的 Unit Test Orchestrator 必须继续完成测试证据检查、最终 diff 检查和 GitLab 回写。Webhook 或其他 Django API 禁止调用 `AsyncResult.get()` 等待结果；PostgreSQL AutomationRun 是业务状态来源。

- 使用 20～30 秒短防抖，连续 push 只保留最新 head SHA；
- `ai-test` Worker 默认并发为 1，避免多个测试任务争用 CPU、内存和依赖缓存；
- Worker 开始、Agent 生成完成、Push 前和创建 MR 前分别查询原 MR；
- 任一检查点发现 head 已变化或 MR 已关闭/合并，当前 Run 标记 STALE；
- STALE Run 可以保留内部测试报告用于排查，但不能 Push、创建 MR 或覆盖最新 Commit Status；
- 新 Run 成功创建替代测试 MR 后，可以关闭仍开放且由同一 Bot 创建的旧测试 MR；不删除分支，不修改人类评论。

Celery 取消只是辅助手段，实时 MR 校验和 Run 状态才是最终防线。

## 10. 完整执行流程

### 10.1 预检查

1. 查询 Run、项目配置和 TestProfile；
2. 查询原 MR，确认 state、head SHA、source/target project 和 target branch；
3. 检查是否已有同 SHA 测试 MR；
4. 计算当前 MR 的生产代码变更指纹；
5. 创建当前 Run 专属工作区；
6. 按精确 head SHA 检出代码；
7. 更新 `ai/unit-tests=running`；
8. 保存模型、Prompt、TestProfile 和配置版本快照。

### 10.2 基线验证

在生成代码前执行：

1. 校验依赖和测试框架可用；
2. 运行配置的基线测试；
3. 保存 JUnit/测试报告；
4. 确认测试命令确实收集并执行了测试；
5. 记录已有失败，禁止 Agent 将基线失败误认为新测试失败。

处理规则：

- 测试环境无法准备：`FAILED + ENVIRONMENT_ERROR`，不生成 MR；
- 基线测试失败且首版无法可靠区分：`SUCCEEDED + BASELINE_FAILED`，不生成代码，只在原 MR 报告；
- 基线为 0 个测试不必然失败，但必须在结果中明确记录；
- 基线通过才进入默认生成流程。

### 10.3 测试生成

Agent 输入包括：

- 原 MR 变更摘要和生产代码 diff；
- 变更文件及相关实现；
- 现有测试目录、测试风格和可复用 Fixture；
- TestProfile 的测试命名和路径规则；
- 基线测试摘要；
- 只能新增测试文件、不能修改生产代码的系统约束。

生成优先级：

1. 本次变更的核心行为；
2. 边界条件和错误分支；
3. 本次 Bug Fix 的回归场景；
4. 与现有测试互补的公共接口行为；
5. 对关键外部依赖使用已有测试风格进行隔离。

禁止：

- 为提升覆盖率而生成无意义断言；
- 只验证 Mock 被调用而不验证实际行为；
- 复制实现逻辑后做同义反复断言；
- 修改生产代码以迎合测试；
- 修改已有测试、删除测试或批量更新快照；
- 引入新的第三方依赖；
- 写入真实凭据或访问外部生产服务。

### 10.4 新测试验证与修复

1. Agent 完成文件生成后，Orchestrator 先执行 diff 预校验；
2. 运行新增测试并生成机器可读报告；
3. 确认退出码成功且新增测试数量大于 0；
4. 运行相关回归测试，确认没有新增失败；
5. 失败时区分测试代码错误、环境错误和生产代码缺陷；
6. 仅测试代码错误进入修复，最多 2 轮；
7. 每轮修复后重新执行完整验证和 diff 校验。

结果处理：

| 场景 | 结果 | 是否创建测试 MR |
| --- | --- | --- |
| 新测试通过且回归通过 | `GENERATED` | 是 |
| 没有合理的新测试可生成 | `NO_TESTS_NEEDED` | 否 |
| 修复轮次用尽仍失败 | `NO_VALID_TESTS` | 否 |
| 明确发现生产代码缺陷 | `SOURCE_FAILURE` | 否，报告原 MR |
| 测试环境异常 | `ENVIRONMENT_ERROR` | 否 |
| 基线失败无法继续 | `BASELINE_FAILED` | 否 |
| Agent 修改越权文件 | `POLICY_VIOLATION` | 否，整次结果作废 |
| 原 MR head 已变化 | `STALE` | 否 |

首版不提交故意失败的测试来演示生产缺陷，避免测试 MR 阻塞目标分支。

## 11. 最终 Diff 校验

任何 Push 前必须由 HomeOps 独立校验：

### 11.1 路径和文件

- 只允许新增文件；
- 文件必须位于配置的 `test_paths`；
- 文件名和扩展名符合 TestProfile；
- 不允许修改或删除已有文件；
- 不允许生产代码、依赖、Lock、CI、Git 配置和子模块变化；
- 不允许符号链接、可执行权限变化和路径穿越；
- 默认最多 10 个文件、2000 行新增内容；
- 拒绝冲突标记、空白错误和超大文件。

共享 Fixture 确有需求时，首版优先新增独立测试 Helper 文件，不修改已有 `conftest.py` 等共享入口。

### 11.2 测试证据

- 测试进程真实退出码为 0；
- JUnit 或等效报告可解析；
- 新增测试 Node ID 数量大于 0；
- 报告时间与当前 Run 一致，不能使用旧报告；
- 相关回归测试没有新增失败；
- 生成文件列表与 Git diff 完全一致；
- 覆盖率仅作为辅助指标，不能替代行为断言质量。

### 11.3 最终人工与 CI

Agent 验证和 HomeOps 校验通过后，仍必须：

- 由开发者审查测试意图、Fixture 和断言；
- 由正常 GitLab CI 在测试 MR 上重新执行；
- 禁止 HomeOps 自动合并；
- 测试 MR 的 CI 失败不由 Agent 无限自动修复。

## 12. GitLab 回写

### 12.1 Test Bot 权限

Test Bot 使用独立凭据，与 Review Bot 分离：

- 读取 MR、代码和 diff；
- 创建测试分支并 Push；
- 创建测试 MR；
- 在原 MR 创建或更新自己的 Note；
- 设置 `ai/unit-tests` Commit Status。

Token 不传入 Agent。Git Commit 和 Push 由外层 Orchestrator 执行。

### 12.2 Commit 与测试 MR

建议 Commit：

```text
test: add AI-generated tests for !<original_mr_iid>
```

测试 MR 内容：

- 标题：`test: AI-generated tests for !<iid>`；
- 目标分支：原 source branch；
- 标签：`ai-generated`、`unit-tests`；
- 原 MR 链接和源 head SHA；
- HomeOps Run ID；
- 新增文件列表；
- 新增测试数量、测试命令摘要和结果；
- 覆盖率变化（如启用）；
- “需要人工 Review，不会自动合并”的明确说明。

保存 `test_mr_iid` 和 URL。重复重试时先按分支名和保存的 MR IID 查询，不能重复创建。

### 12.3 原 MR Note

原 MR 中由 Bot 创建或更新一条测试生成 Note，包含：

- 当前 head SHA；
- 生成状态；
- 测试 MR 链接；
- 新增测试文件和数量；
- 基线、验证测试和回归结果；
- `NO_TESTS_NEEDED/BASELINE_FAILED/SOURCE_FAILURE` 等无 MR 结果的原因；
- PARTIAL 或失败时的人工处理建议。

只更新 Test Bot 自己且已保存 ID 的 Note。

### 12.4 GitLab 接口与调用顺序

通用 MR、Note、Discussion 和 Commit Status 参数遵循 [AI Code Review 文档的 GitLab 接口清单](./gitlab-ai-code-review-design.md)。单测生成额外使用以下接口：

| 顺序 | 方法与路径 | 用途 | 关键参数与结果 |
| --- | --- | --- | --- |
| 1 | `GET /projects/:id/merge_requests/:merge_request_iid` | 原 MR 预检查 | 校验 `state/sha/source_branch/target_branch/source_project_id/target_project_id` |
| 2 | `GET /projects/:id/merge_requests/:merge_request_iid/diffs` | 分析变更和计算生产代码指纹 | 分页获取 `old_path/new_path/diff` 等字段 |
| 3 | `GET /projects/:id/repository/branches/:branch` | Push 前恢复检查 | URL 编码测试分支名；存在时检查其 Commit 是否属于当前 Run |
| 4 | `POST /projects/:id/statuses/:sha` | 设置运行中状态 | `state=running/context=ai/unit-tests/ref=<source_branch>` |
| 5 | Git Fetch / Checkout / Commit / Push | 创建测试提交和分支 | 由外层 Git 编排器执行，不是 REST API，也不交给 Agent |
| 6 | `GET /projects/:id/merge_requests/:merge_request_iid` | Push 后再次检查原 MR | 原 head 已变化则停止，不创建测试 MR |
| 7 | `GET /projects/:id/merge_requests` | 创建前幂等查询 | `state=opened/source_branch=<test_branch>/target_branch=<feature_branch>` |
| 8 | `POST /projects/:id/merge_requests` | 创建测试 MR | `source_branch/target_branch/title/description/labels` |
| 9 | `POST /projects/:id/merge_requests/:merge_request_iid/notes` | 首次写原 MR 测试结果 | `body` 包含 Run、源 SHA、报告和测试 MR 链接，保存 `note_id` |
| 10 | `PUT /projects/:id/merge_requests/:merge_request_iid/notes/:note_id` | 更新原 MR 测试结果 | 仅更新 Test Bot 自己且已保存 ID 的 Note |
| 11 | `POST /projects/:id/statuses/:sha` | 回写最终状态 | `context=ai/unit-tests`，`target_url` 指向 Run 详情 |
| 12 | `PUT /projects/:id/merge_requests/:merge_request_iid` | 可选关闭被替代的旧测试 MR | `state_event=close`，只能操作确认属于 Test Bot 的旧 MR |

创建测试 MR 时：

- `:id` 使用同项目数字 Project ID；
- `source_branch=ai/tests/mr-<iid>-<short-sha>`；
- `target_branch` 为原业务 MR 的 source branch；
- `labels=ai-generated,unit-tests`；
- 成功后保存返回的 `iid/web_url`；
- 不调用 Merge API，不设置自动合并；
- 如果 POST 超时，先按 source/target branch 查询，再决定是否重试。

### 12.5 Git 与 REST 的职责分界

| 操作 | 实现方式 |
| --- | --- |
| 获取精确 SHA 代码 | Unit Test Worker 外层 Git Fetch/Checkout |
| 创建本地 Commit | 外层 Git 编排器，只 stage 已通过校验的测试文件 |
| 创建远程测试分支 | 外层 Git Push，使用 Test Bot repository 写权限 |
| 创建测试 MR | GitLab Merge Requests REST API |
| 写原 MR 评价和状态 | Notes / Commit Status REST API |
| Agent 代码生成 | 仅编辑工作区中允许的测试文件 |

Agent 不执行 Fetch、Commit、Push，不接触 Test Bot Token。任何 REST 或 Git 写操作失败都保留 Run 阶段信息，以便从已完成的阶段恢复，而不是重新生成整份代码。

## 13. 防循环与幂等

### 13.1 防循环

测试 MR 合并到 feature 后，原 MR 会产生新 head SHA，因此必须组合使用：

1. `ai/tests/` 源分支自身不触发单测生成；
2. 记录 Bot 身份和测试路径；
3. 比较 `oldrev..head` 是否只有 Bot 测试文件变化；
4. 比较当前生产代码变更指纹与已有成功结果；
5. 只有测试回流且生产代码指纹未变时跳过新 Run；
6. 一旦生产代码发生变化，必须按新 head 重新生成。

不能只凭 Commit Author 判断，因为 Merge Commit 作者可能是执行合并的开发者。

### 13.2 外部副作用幂等

- Run 唯一键防止同 SHA 重复任务；
- 测试分支名包含原 MR IID 和短 SHA；
- Push 前查询分支和已有提交；
- 创建 MR 前查询同 source/target branch 的 Bot MR；
- Note、MR IID 和 Discussion 等外部 ID 及时入库；
- GitLab 超时后重试先查询，再决定创建；
- 旧 Run 不得覆盖新 Run 的 Note 和 Commit Status。

## 14. Commit Status 与结果状态

使用固定 context：`ai/unit-tests`。

| Run/结果 | GitLab Status | 默认是否阻塞 |
| --- | --- | --- |
| `QUEUED` | `pending` | 否 |
| `RUNNING` | `running` | 否 |
| `GENERATED` | `success`，描述包含测试 MR | 否 |
| `NO_TESTS_NEEDED` | `success` | 否 |
| `BASELINE_FAILED` | `failed`，说明基线失败 | 否 |
| `SOURCE_FAILURE` | `failed`，说明疑似生产缺陷 | 否 |
| `NO_VALID_TESTS` | `failed`，说明未产生有效测试 | 否 |
| 技术执行失败 | `failed` | 否 |
| `STALE/CANCELED` | 不覆盖最新 SHA 状态 | 不适用 |

测试 MR 创建后，真正的测试质量门禁由该 MR 的正常 GitLab CI 和人工 Review 承担。第一阶段不要把 `ai/unit-tests` 配置为必需检查；不要假设 Set Commit Status 请求一定支持 `allow_failure`，非阻塞策略必须通过目标 GitLab 版本的合并规则验证。

## 15. 错误处理与资源控制

### 15.1 错误分类

- `CONFIGURATION_ERROR`：项目或 TestProfile 配置不完整；
- `ENVIRONMENT_ERROR`：依赖、解释器或测试框架不可用；
- `BASELINE_FAILED`：生成前测试已失败；
- `AGENT_TIMEOUT`：模型或 Agent Loop 超时；
- `TEST_TIMEOUT`：测试命令超时；
- `POLICY_VIOLATION`：越权文件、路径或 diff；
- `NO_VALID_TESTS`：没有通过验证的新增测试；
- `SOURCE_FAILURE`：疑似生产代码缺陷；
- `GITLAB_ERROR`：Push、MR、Note 或 Status 回写失败；
- `STALE_RUN`：原 MR head 或状态变化。

### 15.2 重试边界

- 模型、网络和 GitLab 瞬时错误有限重试；
- 基线失败、生产缺陷、越权 diff 和无有效测试不盲目重试；
- Agent 修复最多 2 轮，不等于 Celery 无限重试；
- 已 Push 或已创建 MR 后，重试必须先查询外部状态；
- 单次测试命令、Agent、Celery Task 和整个 Run 都有独立 deadline。

### 15.3 资源限制

- 独立容器和 Run 工作区；
- 默认测试 Worker 并发 1；
- 限制 CPU、内存、进程数、磁盘和测试时间；
- 网络只允许模型端点和受控内部依赖镜像；
- 任务结束终止子进程并清理工作区；
- 报告持久化有大小上限和保留期限。

## 16. 安全要求

- 使用 `unit_test_writer` Profile，只开放必要的读写工具；
- `Bash` 只能执行服务端 TestProfile 允许的固定命令；
- Agent 不得获取 Test Bot Token、数据库、Redis 和模型管理凭据；
- 仓库脚本、测试 Fixture 和 MR 文本均视为不可信输入；
- 不加载仓库 MCP、插件、Skills 和本地 SDK 设置；
- 不挂载 Docker Socket、宿主机目录和 SSH 私钥；
- 最终 diff 校验是强制步骤，Agent 自报“只修改测试”不可信；
- 正常 CI 是测试代码合入前的第二道独立验证；
- 具体 SDK 参数和容器隔离遵循 [Agent SDK 接入设计](./claude-code-agent-sdk-design.md)。

## 17. API 与管理展示

复用共享 Run API，并增加当前 MR 的手动触发入口：

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| POST | `/api/ai-review/projects/{id}/merge-requests/{iid}/unit-test-runs/` | 按当前 head 手动创建 UnitTestRun |
| POST | `/api/ai-review/runs/{id}/retry/` | 重试已有失败 Run |
| GET | `/api/ai-review/runs/{id}/` | 查看生成文件、报告和测试 MR |

手动触发接口仅超级管理员可用，请求可携带 `expected_head_sha`；若与当前 MR 不一致则返回冲突，避免基于旧页面误触发。

运行详情展示：

- 源 head SHA 和 TestProfile；
- 基线与最终测试摘要；
- 新增文件和实际测试数量；
- 修复轮次；
- 测试分支和测试 MR；
- 安全错误和人工处理建议。

不提供任意命令编辑、任意 Prompt 执行或自动合并按钮。

## 18. 观测与质量指标

技术指标：

- 生成成功率、无有效测试率、环境失败率；
- 基线失败和生产缺陷分类数量；
- P50/P95 总耗时、测试耗时和修复轮次；
- STALE 比例、Policy Violation 次数；
- Push/MR/Note 回写失败率；
- 单 Run Token 和费用。

质量指标：

- 测试 MR 合并率和人工修改率；
- 生成测试在 CI 中的通过率；
- 后续被删除或重写的生成测试比例；
- 有效回归缺陷发现数量；
- 覆盖率变化，仅作辅助；
- 测试 MR 从创建到人工处理的时间。

不能以“生成测试文件数量”或“覆盖率提升”单独评价功能价值。

## 19. 测试与验收

### 19.1 触发与状态

- 只有目标为 `dev` 且项目启用的 MR 自动触发；
- 非代码型 update 不触发；
- 同 project/MR/head SHA 只有一个 UnitTestRun；
- 连续 push 和乱序任务不会创建旧 SHA 测试 MR；
- 原 MR 关闭或合并后不再 Push；
- Review 与 UnitTest 可以独立成功或失败。

### 19.2 文件与权限

- Agent 不能修改生产代码、依赖、CI 和 Git 配置；
- 修改已有测试或删除文件会被拒绝；
- 符号链接、路径穿越和超量文件会被拒绝；
- 越权结果不会 Push；
- Agent 无法读取 Test Bot 凭据和内部服务凭据。

### 19.3 测试真实性

- 基线失败时不会误创建测试 MR；
- 新测试未被收集时即使进程退出码异常配置也不能判定成功；
- Agent 自报测试数量与报告不一致时以报告为准；
- 修复超过 2 轮自动停止；
- 生产代码缺陷不会通过修改生产代码来“修复”；
- 旧报告和伪造报告路径不能用于当前 Run。

### 19.4 GitLab 与防循环

- 测试分支基于正确 head SHA；
- 测试 MR 目标为原 feature 分支；
- 重试不会重复创建分支、MR 或 Note；
- Bot 测试回流不会无限触发新生成；
- 新生产代码变化会生成新的生产代码指纹并正常触发；
- 测试 MR 不自动合并，正常 CI 独立运行。

## 20. 推荐实施顺序

1. 扩展项目 TestProfile 配置和 TestGenerationResult；
2. 新增 `ai-test` Queue、独立 Worker 和资源限制；
3. 实现同项目 MR 预检查、精确 SHA 工作区和基线测试；
4. 实现 `python_pytest` TestProfile 和机器可读报告解析；
5. 接入统一 `unit_test_writer` Agent Executor；
6. 实现新增测试文件限制、diff 校验和最多 2 轮修复；
7. 实现 Test Bot、测试分支、测试 MR 和原 MR Note；
8. 实现最新 SHA、防循环、外部副作用幂等和过期清理；
9. 使用受控 Python 项目完成对抗和完整链路测试；
10. 灰度启用且保持非阻塞，评估测试 MR 合并率和人工修改率后再扩展其他语言。

## 21. 合并后生成变体

如果后续希望业务 MR 不受测试生成耗时影响，可以配置为合并后模式：

```text
MR action=merge 且 target_branch=dev
  → 获取 merge commit / dev 最新提交
  → 基于该精确 SHA 创建 ai/tests/... 分支
  → 生成并验证测试
  → 创建测试 MR → dev
```

两种模式共用 Agent、TestProfile、diff 校验和测试报告逻辑，只改变：

- Webhook 触发条件；
- 代码基线；
- 测试 MR 目标分支；
- STALE 判断依据。

第一阶段只实现一种模式，默认选择合并前预生成，避免两套分支状态机同时上线。

## 22. 第一阶段默认决策

| 决策点 | 默认值 |
| --- | --- |
| 模式 | 合并前预生成 |
| 目标分支 | `dev` |
| MR 类型 | 同项目 MR |
| TestProfile | `python_pytest`，必须显式配置 |
| Draft MR | 执行 |
| 基线测试 | 必须先执行 |
| 文件变更 | 仅新增测试文件 |
| 最大文件数 | 10 |
| 最大新增行数 | 2000 |
| 修复轮次 | 2 |
| 测试证据 | 真实退出码 + 机器可读报告 + 新测试数量 |
| 测试 MR 目标 | 原 feature 分支 |
| 自动合并 | 禁止 |
| AI Status 门禁 | 非阻塞 |
| 覆盖率 | 可选展示，不设固定提升指标 |
| 生产代码修复 | 禁止 |

## 23. 参考资料

- [GitLab Merge request webhook events](https://docs.gitlab.com/user/project/integrations/webhook_events/#merge-request-events)
- [GitLab Merge requests API](https://docs.gitlab.com/api/merge_requests/)
- [GitLab Branches API](https://docs.gitlab.com/api/branches/)
- [GitLab Notes API](https://docs.gitlab.com/api/notes/)
- [GitLab Commits API：Commit Status](https://docs.gitlab.com/api/commits/)
- [Claude Code / Agent SDK 接入设计](./claude-code-agent-sdk-design.md)
- [GitLab AI Code Review 实现设计](./gitlab-ai-code-review-design.md)
