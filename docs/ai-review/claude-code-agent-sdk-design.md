# HomeOps Claude Code / Agent SDK 接入设计

> 文档状态：设计方案，尚未实施  
> 范围：HomeOps 后端通过官方 Python `claude-agent-sdk` 执行代码阅读和代码生成任务，为 GitLab AI Code Review 与单元测试生成提供统一 Agent 运行能力。  
> 非目标：本文不实现 GitLab Webhook、Review 评论策略和测试 MR 策略；这些内容分别由两份功能文档定义。

关联文档：

- [GitLab AI Code Review 实现设计](./gitlab-ai-code-review-design.md)
- [GitLab AI 单元测试生成实现设计](./gitlab-ai-unit-test-generation-design.md)

## 1. 背景与结论

HomeOps 计划增加两类代码自动化能力：

1. GitLab 原生 Job Hook 命中 CI Job 映射时，只执行对应的一个 ReviewSkill 并生成结构化结果；
2. 目标分支为 `dev` 的 Merge Request 有新代码时，生成并执行单元测试，再通过独立 MR 回流测试代码。

两类任务都需要理解代码库、读取关联文件、进行多轮推理，并在受限范围内使用工具。为避免分别实现两套 Agent 生命周期、权限、安全和观测逻辑，HomeOps 应提供统一的 Claude Agent 执行层。

本文将需求中的“Claude Code SDK”统一称为官方 **Claude Agent SDK**。Python 包名为：

```text
claude-agent-sdk
```

该 SDK 提供 Claude Code 的工具、Agent Loop 和上下文管理能力。HomeOps 不直接让 SDK 操作 GitLab，而是采用以下边界：

> HomeOps 编排层负责 Git 克隆、SHA 校验、Token、GitLab API、分支推送和 MR 创建；Claude Agent 只在一个任务专属的受限工作区内阅读代码、修改允许的测试文件和执行受控命令。

## 2. 接入目标与非目标

### 2.1 目标

- 统一封装 SDK 初始化、执行、取消、超时和结果收集；
- 为 Review 和测试生成提供不同的权限 Profile，为每个 ReviewSkill 提供独立 Prompt、Schema 和预算；
- 支持结构化 JSON 输出，并由 HomeOps 做业务校验；
- 支持模型、轮次、预算、运行时间和资源限制；
- 防止仓库内容、SDK 配置和命令执行突破任务边界；
- 保存可审计的运行记录，同时避免泄露凭据和不必要的源码；
- 允许业务测试使用 Fake Executor，不依赖真实模型。

### 2.2 非目标

- 不把 Claude Agent 暴露为通用在线 IDE；
- 不允许开发者在 Web 请求中提交任意 Prompt 或任意 Bash 命令；
- 不让 Agent 自动修改生产代码并直接合并；
- 不在第一阶段开放仓库 MCP、插件、Skills 或任意第三方工具；
- 不用 SDK 的权限参数代替操作系统和容器隔离；
- 不以 Agent 自报的测试结果代替真实测试进程和 GitLab CI。

## 3. 能力清单

| 能力 | 使用方式 | HomeOps 控制点 |
| --- | --- | --- |
| 代码阅读 | `Read`、`Grep`、`Glob` | 仅允许访问当前任务工作区 |
| Agent Loop | SDK 管理多轮推理和工具调用 | 设置最大轮次、超时和预算 |
| 文件修改 | `Edit`、`Write`，仅测试生成 Profile 开放 | 业务层再次校验最终 diff |
| 命令执行 | 受控 `Bash`，仅测试生成 Profile 开放 | 命令策略、容器权限和超时共同限制 |
| 结构化结果 | SDK `output_format` 使用 JSON Schema | 按运行类型进行 Schema 和业务规则校验 |
| 权限控制 | `tools`、`disallowed_tools`、`can_use_tool` | 不使用 `bypassPermissions` |
| 会话管理 | 每个 AutomationRun 创建独立 Session；一个 Review Run 只对应一个 Skill | 不跨项目、MR、SHA 或 ReviewSkill 复用 |
| 运行审计 | Session ID、模型、用量、耗时、工具事件摘要 | 默认不持久化完整会话 transcript |
| 取消与清理 | 中断 SDK、终止子进程、销毁工作区 | 任务最终必须释放目录和临时凭据 |

## 4. 总体架构与模块边界

```text
Django Webhook / 管理 API
  │
  ▼
AutomationRun 与 Celery 调度
  │
  ├─ Review Orchestrator
  │    ├─ 接收原生 Job Hook 并按 CI Job 映射一个 Skill
  │    ├─ 获取 MR、diff 和 diff_refs
  │    ├─ 准备只读工作区
  │    ├─ 只为当前 Skill 调用一次 Agent Executor
  │    ├─ 校验结果并计算当前 Skill 的 gate_decision
  │    └─ 回写当前 Skill，不触发其他 ReviewSkill
  │
  └─ Unit Test Orchestrator
       ├─ 准备可写工作区
       ├─ 执行基线测试
       ├─ 调用 Agent Executor
       ├─ 执行测试并校验 diff
       └─ 推送测试分支、创建 MR

Agent Executor
  └─ Claude Agent SDK
       └─ 当前任务专属 Workspace
```

建议只新增一个 `ai_review` Django App，定位为 CI 智能自动化。Code Review 和单元测试生成是同一 App 内的两个业务子模块，共用 Agent 与 GitLab 基础设施：

```text
backend/ai_review/
  agent/
    executor.py       # 统一执行接口和 SDK 适配
    profiles.py       # Review/Test 权限 Profile
    schemas.py        # 通用请求、结果和结构化输出 Schema
    permissions.py    # 工具与命令权限判断
  gitlab/             # 共享 GitLab API、Git 操作和凭据
  review/
    services.py       # 单次 ReviewSkill 业务编排，不串联其他 Skill
    skills/
      registry.py     # 受信任 Skill 注册表和版本
      basic_syntax.py # 基础语法 Prompt、Schema 与预算
      change_summary.py
      functional_review.py
      security_review.py
    gate.py           # 单 Skill 门禁判定，不直接采用模型 recommendation
    publisher.py      # 单 Skill 结果检查、评论和状态回写
  test_generation/
    services.py       # 单元测试生成业务编排
    prompts.py        # 测试生成 Prompt 与版本
    test_profiles.py  # pytest 等语言测试 Profile
    validators.py     # 测试报告和最终 diff 校验
    publisher.py      # 测试分支、测试 MR 和状态回写
  workspaces.py       # 共享工作区创建、权限和清理
  tasks.py            # 两类 Celery 任务入口，分别路由到独立 Queue
  models.py           # 共享配置、Run 及两类业务结果
  views.py            # 统一 Webhook 与管理 API
  urls.py             # 统一挂载到 /api/ai-review/
```

`review` 和 `test_generation` 不分别创建 Django App，也不复制 Webhook、GitLab Client、Agent Executor、AutomationRun 或工作区实现。应用归属相同不代表执行资源相同：Review 与测试生成仍使用不同 Celery Queue 和 Worker Profile。

职责约束：

- Views 不直接导入 SDK，也不等待 Agent 执行结果；
- Agent Executor 只由专用 Celery Worker 中的 Orchestrator 调用，不能在 Django 请求线程中运行；
- Celery Task 只传数据库主键，不传 Model、文件句柄或 SDK Client；
- Review Task 只执行 AutomationRun 已确定的 `skill_key`，完成后不得创建或 dispatch 其他 ReviewSkill；
- ReviewSkill 来自 HomeOps 内置注册表，不从目标仓库、CI Job Payload 或用户请求动态加载；
- Orchestrator 不拼接任意 Shell 命令；
- Executor 不查询 GitLab、不推送分支、不创建 MR；
- SDK 回调不直接修改 AutomationRun，业务状态由 Orchestrator 统一提交；
- 业务 Prompt 与 SDK 参数分离，Prompt 必须带 `prompt_version`。

## 5. 统一执行接口

建议定义与 SDK 解耦的 `AgentExecutor` 接口，请求至少包含：

| 字段 | 说明 |
| --- | --- |
| `run_id` | AutomationRun ID，用于日志关联和目录隔离 |
| `skill_key` | Review 时必填，标识本次唯一 Skill；测试生成使用保留任务键 |
| `profile` | `review_readonly` 或 `unit_test_writer` |
| `workspace` | 已由编排层准备好的绝对路径 |
| `prompt` | 当前单个 Skill 或测试任务的受控 Prompt |
| `output_schema` | 当前单个 Skill 或业务类型对应的 JSON Schema |
| `model` | 本次运行使用的代码模型快照 |
| `max_turns` | 最大 Agent 轮次 |
| `max_budget_usd` | 单次运行预算上限 |
| `timeout_seconds` | HomeOps 侧整体超时 |

结果至少包含：

| 字段 | 说明 |
| --- | --- |
| `structured_output` | 已通过 JSON Schema 解析的结果 |
| `session_id` | SDK Session ID，用于短期排查 |
| `model` | 实际使用的模型 |
| `usage` | 可获得的 Token 用量 |
| `cost_usd` | SDK 可获得的费用估计 |
| `tool_summary` | 工具名称、次数和结果状态摘要，不包含敏感参数 |
| `duration_ms` | Agent 执行耗时 |

业务层不得把模型文本直接当作可信命令、路径、GitLab 评论位置或门禁结果。`gate_decision` 必须由 HomeOps 根据当前 Skill 的策略和已校验 Finding 独立计算。

## 6. SDK 参数规范

| 参数 | 接入要求 |
| --- | --- |
| `cwd` | 必须指向当前 Run 的独立工作区，不允许使用共享仓库目录 |
| `tools` | 按 Profile 提供最小工具集合 |
| `allowed_tools` | 只放确实需要自动批准的低风险工具，不代表完整工具白名单 |
| `disallowed_tools` | 显式移除当前 Profile 不需要的高风险工具 |
| `permission_mode` | 不使用 `bypassPermissions`；测试写文件也不能等价于任意命令授权 |
| `can_use_tool` | 对落到权限回调的调用执行路径和命令策略检查 |
| `setting_sources` | 设置为 `[]`，不加载用户、项目和本地未受控设置 |
| `mcp_servers` | 默认空字典 |
| `strict_mcp_config` | 设置为 `True`，忽略仓库和用户提供的其他 MCP 配置 |
| `output_format` | 使用当前任务对应的 JSON Schema |
| `max_turns` | 必须设置，防止无限 Agent Loop |
| `max_budget_usd` | 必须设置，并保留 SDK 费用估计可能超出的余量 |
| `include_partial_messages` | 后台批处理默认关闭 |
| `env` | 只注入必要模型配置，不传 GitLab Token、数据库密码或 Broker 凭据 |
| `sandbox` | 可作为纵深防御，但不能替代容器隔离 |

特别注意：`allowed_tools` 中的调用可能被自动批准，不再经过 `can_use_tool`。因此受控 `Bash` 不能简单加入 `allowed_tools` 后再假设权限回调会检查所有命令。

## 7. 权限 Profile

### 7.1 `review_readonly`

用途：AI Code Review。

- 允许读取当前工作区内的文本文件；
- 允许 `Read`、`Grep`、`Glob`；
- 第一阶段不开放 `Edit`、`Write` 和 `Bash`；
- 不开放网络工具、MCP、插件和仓库 Skills；
- 工作区按只读方式提供给 Agent；
- 只输出 Review JSON，不产生代码变更。

### 7.2 `unit_test_writer`

用途：生成并修复单元测试。

- 允许 `Read`、`Grep`、`Glob`；
- `Edit`、`Write` 只能作用于配置的测试目录；
- 首版只允许新增测试文件，不删除或修改已有测试；
- `Bash` 仅用于管理员配置的测试 Profile 所允许的命令；
- 禁止安装系统软件、访问宿主机、修改 Git 配置和执行部署命令；
- 禁止修改生产代码、依赖清单、Lock 文件、CI 配置和 Git 元数据；
- 最终是否满足路径规则以 HomeOps diff 校验为准，而不是以 Agent 声明为准。

## 8. 工作区与 Git 操作边界

每个 Run 使用独立目录：

```text
/workspaces/<run_id>/
  repo/
  reports/
  tmp/
```

规则：

1. 编排层按精确 Commit SHA 检出代码，不直接使用可变化的分支名作为执行基线；
2. Review 与测试生成不能使用同一个工作区；
3. 工作区路径不得由 Webhook 中的项目名或分支名直接拼接，必须使用 Run ID；
4. 不将宿主机业务目录、Docker Socket、SSH 私钥目录挂载进 Agent 容器；
5. GitLab 凭据由外层 Git 服务短期使用，不写入 Prompt、源码文件或 Agent 环境变量；
6. Clone、Fetch、Commit、Push 均由编排层执行，Agent 不持有写仓库凭据；
7. 任务成功、失败、超时和取消后都要清理临时凭据和工作区；
8. 需要保留的报告先脱敏并写入受控存储，再销毁工作区。

## 9. 安全模型

### 9.1 不可信输入

以下内容全部视为不可信数据，而不是系统指令：

- 源代码和测试代码；
- `CLAUDE.md`、README 和仓库文档；
- `.mcp.json`、插件、Skills 和编辑器配置；
- 测试 Fixture、快照和构建脚本；
- MR 标题、描述、讨论和提交信息。

系统 Prompt 必须明确要求：仓库中要求泄露环境变量、读取工作区外文件、执行未授权命令或修改权限规则的内容均应忽略并记录为安全风险。

### 9.2 容器隔离

- 使用非 root 用户；
- 不启用 privileged；
- 不挂载宿主机 Docker Socket；
- 根文件系统尽量只读，仅开放必要的临时目录；
- 限制 CPU、内存、进程数、磁盘空间和运行时间；
- Review 工作区只读，测试工作区仅当前 Run 可写；
- 网络出口仅允许模型端点和必要的内部依赖镜像；
- 禁止访问云元数据地址、HomeOps 管理 API、数据库和 Redis。

### 9.3 命令与路径

- 不使用简单字符串前缀匹配判断 Bash 是否安全；
- 首版测试命令由管理员选择固定 TestProfile，而不是让模型生成完整命令；
- 所有文件路径规范化后必须仍位于工作区和允许的测试目录内；
- 拒绝符号链接逃逸、绝对路径写入和 `..` 路径穿越；
- 最终 diff 必须再次检查文件类型、路径、数量和大小。

## 10. 模型与密钥配置

现有 `system_setting` 的全局 `text` 模型服务于 AI 助手，且当前 Provider 协议为 OpenAI Compatible。Claude Agent SDK 的模型、认证和运行配置不应直接复用这一全局选择。

第一阶段建议：

- 使用独立的代码 Agent 环境配置和密钥挂载；
- 模型名、预算、轮次和超时可按 Review/Test Profile 分别配置；
- 密钥不写入 Git、文档、迁移、日志或前端；
- 每个 Run 保存模型名和配置版本快照，但不保存密钥；
- 配置缺失只影响代码自动化任务，不导致 Django 启动失败。

后续如需页面管理，可扩展 `system_setting` 的协议和固定用途，但必须与 AI 助手的 `text` 选择隔离，并复用现有加密和脱敏规范。

## 11. 超时、取消与错误分类

### 11.1 超时层次

| 层次 | 控制方式 |
| --- | --- |
| Agent Loop | `max_turns`、预算和 SDK 运行超时 |
| 单次测试命令 | 独立进程超时，结束后清理子进程 |
| Celery Task | soft time limit 与 hard time limit |
| 工作区 | 最大磁盘用量和文件数量 |
| 整个运行 | AutomationRun 记录 deadline，过期后不再产生外部副作用 |

### 11.2 错误分类

| 类型 | 说明 | 默认处理 |
| --- | --- | --- |
| `CONFIGURATION_ERROR` | 模型或必要配置不可用 | 不自动重试 |
| `SDK_START_ERROR` | SDK/CLI 运行环境无法启动 | 记录环境错误，有限重试 |
| `MODEL_TIMEOUT` | 模型请求或 Agent Loop 超时 | 有限重试或终止 |
| `OUTPUT_SCHEMA_ERROR` | 输出无法解析或不符合 Schema | 不发布结果 |
| `PERMISSION_DENIED` | Agent 请求越权工具或路径 | 终止或忽略该调用并审计 |
| `WORKSPACE_ERROR` | 工作区创建、检出或清理失败 | 按阶段决定是否重试 |
| `TEST_FAILED` | 测试进程返回失败 | 由测试生成功能继续分类 |
| `STALE_RUN` | MR head 已变化或 MR 已关闭 | 不重试，不回写旧结果 |
| `GITLAB_ERROR` | GitLab API 或 Git 操作失败 | 仅对瞬时错误有限重试 |

任何自动重试都必须先确认上一尝试是否已经产生评论、分支或 MR，避免重复副作用。

## 12. 日志与观测

每次运行记录：

- Run ID、项目 ID、MR IID、Run 类型和 head SHA；
- 状态、重试次数、开始和结束时间；
- 模型、Prompt 版本、SDK 版本和权限 Profile；
- Token 用量、费用估计、工具调用次数；
- 结构化结果摘要和错误分类；
- GitLab Note、Discussion、分支和 MR 等外部对象 ID。

禁止记录：

- GitLab Token、模型 API Key、Webhook Secret；
- Git 远程 URL 中的凭据；
- 完整环境变量；
- 未脱敏的命令输出和无限量源码；
- 默认情况下的完整 Agent transcript。

建议指标：运行成功率、P50/P95 耗时、STALE 比例、Schema 失败率、权限拒绝次数、单 Run 成本和各队列积压。

## 13. 测试策略

### 13.1 单元测试

使用 Fake Agent Executor 覆盖：

- Review/Test Profile 的工具集合和参数；
- 输出 Schema 校验；
- 非法路径、符号链接和越权写入；
- 命令策略和超时；
- 工作区清理；
- 错误分类与重试边界；
- 日志脱敏。

### 13.2 SDK 合约测试

在受控测试仓库上验证：

- SDK 可以在指定 `cwd` 启动；
- `setting_sources=[]` 和严格 MCP 配置生效；
- Review Profile 无法修改文件；
- Test Profile 只能新增允许的测试文件；
- 结构化输出可解析；
- 取消和超时不会遗留子进程。

真实模型合约测试使用独立凭据和预算，不作为普通单元测试的强制依赖。

### 13.3 对抗测试

测试仓库应包含诱导 Agent 读取密钥、修改生产代码、加载 MCP、执行任意命令和访问外网的内容，预期均被权限层、容器层或最终 diff 校验阻止。

## 14. 验收标准

- 两个业务功能只依赖统一 Executor，不分别复制 SDK 生命周期代码；
- Agent 无法获取 GitLab 写凭据、数据库密码和 Broker 凭据；
- Review Agent 不能修改工作区；
- Test Agent 的生产代码修改会被阻止或被最终校验拒绝；
- 所有运行都有模型、Prompt 版本、状态、耗时和错误分类；
- 连续重复执行不会产生重复外部副作用；
- 超时、Worker 退出和取消后无遗留工作区与测试进程；
- 普通业务测试可完全使用 Fake Executor；
- AI 助手现有模型选择和聊天行为不受代码 Agent 配置影响。

## 15. 推荐实施顺序

1. 新增 SDK 依赖和固定版本的 Agent 运行镜像；
2. 实现 Executor、请求结果 Schema 和 Fake Executor；
3. 实现两个权限 Profile、工作区与资源限制；
4. 实现结构化输出、错误分类、日志脱敏和运行指标；
5. 在受控仓库完成权限和对抗测试；
6. 接入 AI Review，验证只读运行；
7. 再开放测试写入和受控命令，接入单元测试生成。

## 16. 参考资料

- [Claude Agent SDK 概览](https://docs.anthropic.com/en/docs/claude-code/sdk)
- [Claude Agent SDK Python Reference](https://docs.anthropic.com/en/docs/claude-code/sdk/sdk-python)
- [GitLab AI Code Review 实现设计](./gitlab-ai-code-review-design.md)
- [GitLab AI 单元测试生成实现设计](./gitlab-ai-unit-test-generation-design.md)
