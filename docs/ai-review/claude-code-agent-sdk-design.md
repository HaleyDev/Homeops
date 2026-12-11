# HomeOps Claude Code / Agent SDK 接入设计

> 文档状态：公共只读执行层已实现，真实 SDK/模型合约测试待执行
> 范围：HomeOps 后端通过官方 Python `claude-agent-sdk` 执行代码阅读和代码生成任务，为 GitLab AI Code Review 与单元测试生成提供统一 Agent 运行能力。
> 当前阶段：已实现 Code Review 只读执行层。任务准备层完成 Clone、Checkout 和 diff 生成，并将受信任 Skill 文件复制到任务工作区；Claude 只读取该工作区。
> 实现位置：`backend/utils/claude_code/`；独立演示代码已删除，业务 Worker 接入留待 `ai_review` 后续任务。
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
- 当前阶段为 Review 提供固定只读权限，并通过受控 Skill 包管理独立指令和 Schema；轮次、预算和超时首版使用统一执行配置；
- 支持结构化 JSON 输出，并由 HomeOps 做业务校验；
- 支持模型、轮次、预算、运行时间和资源限制；
- 防止仓库内容、SDK 配置和命令执行突破任务边界；
- 保存可审计的运行记录，同时避免泄露凭据和不必要的源码；
- 允许业务测试使用 Fake Executor，不依赖真实模型。

### 2.2 非目标

- 不把 Claude Agent 暴露为通用在线 IDE；
- 不允许开发者在 Web 请求中提交任意 Prompt 或任意 Bash 命令；
- 不让 Agent 自动修改生产代码并直接合并；
- 不在第一阶段开放 MCP、插件或任意第三方工具；只加载 HomeOps 复制到任务根目录的当前 Skill，不加载目标仓库自带的 `.claude` 配置和 Skills；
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
| 并发执行 | 同一个 Executor 可同时运行多个独立 Run | 每次调用隔离 Options、Session、权限和消息收集器；Worker 控制并发上限 |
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
  │    ├─ 只为当前 Skill 调用一次 Claude Code Executor
  │    ├─ 校验结果并计算当前 Skill 的 gate_decision
  │    └─ 回写当前 Skill，不触发其他 ReviewSkill
  │
  └─ Unit Test Orchestrator
       ├─ 准备可写工作区
       ├─ 执行基线测试
       ├─ 调用 Claude Code Executor
       ├─ 执行测试并校验 diff
       └─ 推送测试分支、创建 MR

Claude Code Executor
  └─ Claude Agent SDK
       └─ 当前任务专属 Workspace
```

只保留一个 `ai_review` Django App 承载 CI 智能自动化业务，SDK 接入则上移到项目级公共模块，避免通用执行层依赖具体 App：

```text
backend/utils/claude_code/
  __init__.py         # 稳定的公共导出，不暴露 SDK 类型
  types.py            # ReviewExecutionResult 等 SDK 无关数据类型
  errors.py           # 带稳定英文错误代码的公共异常
  permissions.py      # 固定只读工具、工作区路径与符号链接逃逸检查
  executor.py         # ClaudeCodeExecutor：原生异步接口与并发任务隔离
  testing.py          # 供业务单元测试使用的 FakeClaudeCodeExecutor
  tests.py            # Mock SDK、权限边界、Schema、超时和 Fake 测试

backend/ai_review/
  review/
    services.py       # 单次 ReviewSkill 业务编排，不串联其他 Skill
    skills/           # 受信任 SKILL.md 与 output_schema.json
    gate.py           # 单 Skill 门禁判定
    publisher.py      # 单 Skill 结果检查、评论和状态回写
  test_generation/    # 后续单元测试生成业务
  workspaces.py       # 工作区创建、权限和清理
  tasks.py            # Celery 任务入口
  models.py           # 共享配置、Run 及业务结果
  views.py            # Webhook 与管理 API
  urls.py             # 统一挂载到 /api/ai-review/
```

公共模块只依赖 Python、Claude Agent SDK 与 JSON Schema 校验器，不导入 Django、`ai_review`、GitLabClient 或 `system_setting`。调用方向固定为 `ai_review` Orchestrator → `utils.claude_code` → `claude_agent_sdk`；SDK Message 和 Options 均留在适配层内部。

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

### 5.1 任务准备与运行时工作区

Clone、Checkout、MR diff 获取和 Skill 复制全部在调用 Claude 之前由 `ai_review` Worker 完成。每次任务使用独立工作区，推荐布局为：

```text
/workspaces/<run_id>/
  repo/                                      # 已 Clone 并切换到 MR head SHA
  review_diff.patch                          # 外层生成的完整 MR diff
  .claude/skills/<skill_key>/
    SKILL.md                                 # 从 HomeOps 受信任 Skill 库复制
    output_schema.json                       # 当前 Skill 的结构化输出 Schema
```

`cwd` 指向 `/workspaces/<run_id>`，而不是直接指向 `repo/`。这样项目级 Skill 和指令来自 HomeOps 准备的任务目录，目标仓库自带的 `.claude` 配置不会因为位于工作区根目录而自动进入评审上下文。

首版公共入口拟定义为 `ClaudeCodeExecutor.execute()`，业务 Worker 每次只执行一个已经复制到工作区的 Skill：

```python
result = await executor.execute(
    run_id=run.id,
    workspace=run_dir,
    skill_name=run.skill_key,
)
```

完整调用链为：

```text
build_name
  → ai_review 映射 skill_key
  → 从受信任 Skill 库解析对应 Skill 包
  → 创建独立 run_dir
  → GitLabClient 按精确 SHA Clone/Checkout 到 run_dir/repo
  → 外层生成 run_dir/review_diff.patch
  → 将 Skill 包复制到 run_dir/.claude/skills/<skill_key>/
  → ClaudeCodeExecutor.execute(run_id, run_dir, skill_key)
  → ReviewExecutionResult
```

`run_id` 只用于日志关联。Executor 不创建、Clone、生成 diff、复制 Skill 或清理工作区，这些均由 `ai_review` 编排层负责。`execute()` 是原生异步接口，业务 Worker 必须 `await` 其完成，不能在 Django Web 请求线程中等待模型结果。

同一个 Executor 实例可以被多个协程同时调用。每次调用都会创建独立的 SDK Options、只读权限策略、消息收集器、Query 和 Session，不共享运行状态；每次超时或取消只影响当前任务。调用方必须为每个 Run 提供独立工作区，并在该 Run 结束前保留其目录。Executor 不内置任务队列或全局并发上限，专用 Worker 应根据 CPU、内存、SDK 子进程数和模型限流配置控制并发数。若同步 Celery Task 需要适配异步编排，只能在 Worker 最外层通过一次 `asyncio.run()` 启动整个异步流程，而不是为每个 SDK 调用分别创建事件循环。

### 5.2 Skill 包与 Executor 配置

受信任 Skill 源文件由 `ai_review` 按版本管理，例如：

```text
backend/ai_review/review/skills/
  basic_syntax/
    SKILL.md
    output_schema.json
  functional_review/
    SKILL.md
    output_schema.json
```

`SKILL.md` 负责评审规则、`prompt_version`、固定输入路径 `repo/` 与 `review_diff.patch` 以及输出要求；`output_schema.json` 供 Executor 设置 SDK 的 `output_format`。首版所有 ReviewSkill 使用统一的只读工具集、轮次、预算和超时配置，后续确有差异时再引入独立的 Skill 执行元数据。

模型和认证属于 Executor 实例配置，不要求每个业务调用重复传入：

| 配置 | 说明 |
| --- | --- |
| `model` | 独立代码评审模型，不复用 AI 助手的全局 `text` 选择 |
| `env` | 仅显式补充必要模型配置；父进程环境清理由专用 Worker/容器负责 |
| `cli_path` | 可选的 CLI 路径，默认使用 SDK 随包提供的 Claude Code CLI |

Executor 只验证目标 Skill 包已经存在于当前工作区，并通过 `skills=[skill_name]`、`setting_sources=['project']` 和显式 `/<skill_name>` 调用加载它；公共模块不解析 `build_name`，也不从数据库或目标仓库选择 Skill。

### 5.3 执行结果

`ReviewExecutionResult` 至少包含：

| 字段 | 说明 |
| --- | --- |
| `structured_output` | 已通过 JSON Schema 解析的结果 |
| `session_id` | SDK Session ID，用于短期排查 |
| `model` | 实际使用的模型 |
| `usage` | 可获得的 Token 用量 |
| `cost_usd` | SDK 可获得的费用估计 |
| `tool_summary` | 工具名称、次数和结果状态摘要，不包含敏感参数 |
| `duration_ms` | Agent 执行耗时 |
| `num_turns` | 实际 Agent 轮次 |

业务层不得把模型文本直接当作可信命令、路径、GitLab 评论位置或门禁结果。`gate_decision` 必须由 HomeOps 根据当前 Skill 的策略和已校验 Finding 独立计算。

## 6. SDK 参数规范

| 参数 | 接入要求 |
| --- | --- |
| `cwd` | 必须指向当前 Run 的独立任务根目录，不允许使用共享仓库目录 |
| `tools` | 当前阶段固定为 `Skill`、`Read`、`Grep`、`Glob` |
| `allowed_tools` | 首版保持空列表，让调用落到权限回调；该字段不是完整工具白名单 |
| `disallowed_tools` | 显式移除 Edit、Write、Bash 和网络等高风险工具 |
| `permission_mode` | 使用 `default`，不使用 `bypassPermissions` 或自动编辑模式 |
| `can_use_tool` | 检查工具白名单、路径归一化、符号链接逃逸和 Glob/Grep 路径模式 |
| `setting_sources` | 仅设置为 `['project']`，从 HomeOps 准备的任务根目录加载受控 Skill，不加载用户和本地设置 |
| `skills` | 仅包含当前任务的 `skill_name`，限制主 Agent 可使用的 Skill |
| `mcp_servers` | 默认空字典，当前阶段不接入自定义 MCP |
| `strict_mcp_config` | 设置为 `True`，忽略仓库和用户提供的其他 MCP 配置 |
| `output_format` | 使用任务工作区内当前 Skill 的 `output_schema.json` |
| `max_turns` | 必须设置，防止无限 Agent Loop |
| `max_budget_usd` | 必须设置，并保留 SDK 费用估计可能超出的余量 |
| `include_partial_messages` | 后台批处理默认关闭 |
| `env` | 只显式补充必要模型配置；SDK 会继承父进程环境，因此专用 Worker 不得预置 GitLab Token、数据库密码或 Broker 凭据 |
| `sandbox` | 可作为纵深防御，但不能替代容器隔离 |

特别注意：`allowed_tools` 中的调用可能被自动批准，不再经过 `can_use_tool`。因此首版 Review 不通过该字段自动批准读取工具，后续受控 `Bash` 也不能简单加入 `allowed_tools` 后再假设权限回调会检查所有命令。

## 7. 权限策略

### 7.1 Code Review 固定只读策略

用途：AI Code Review。

- 允许读取当前工作区内的文本文件；
- 允许 `Skill`、`Read`、`Grep`、`Glob`；
- 只允许执行 HomeOps 已复制到任务根目录的当前 Skill；
- 第一阶段不开放 `Edit`、`Write` 和 `Bash`；
- 不开放网络工具、MCP、插件和目标仓库自带的 Skills；
- 工作区按只读方式提供给 Agent；
- 只输出 Review JSON，不产生代码变更。

### 7.2 后续单元测试扩展（不在当前阶段）

未来如启动测试生成，再新增独立写权限策略，不改变当前 Review 调用契约。届时需要：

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
  repo/                               # 目标代码，固定到精确 SHA
  review_diff.patch                   # 外层生成的完整 MR diff
  .claude/skills/<skill_key>/         # 本次任务唯一受控 Skill 包
    SKILL.md
    output_schema.json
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
- 模型名、预算、轮次和超时由 Executor 独立配置；后续测试生成使用单独配置；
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

使用 Fake Claude Code Executor 覆盖业务编排，并对真实 Executor 使用 Mock SDK 消息验证：

- 工作区与 Skill 参数正确映射到 SDK Options；
- Review 只读工具集合、空 `allowed_tools` 和权限回调；
- 输出 Schema 校验；
- 非法路径、绝对路径、路径穿越和符号链接逃逸；
- 整体超时与 SDK 错误分类；
- 同一个 Executor 并发运行多个工作区时，Session、模型、工具统计和结构化结果互不串扰；
- 一个并发任务超时或取消时，不影响其他任务继续执行；
- 日志不包含 Prompt、源码、工具参数、环境变量或凭据。

工作区创建、Clone 和清理由 `ai_review` 测试单独覆盖，不属于公共 Executor。

### 13.2 SDK 合约测试

在受控测试仓库上验证：

- SDK 可以在指定 `cwd` 启动；
- `setting_sources=['project']` 只加载任务根目录中已复制的当前 Skill，严格 MCP 配置生效；
- Review Agent 无法修改文件；
- 结构化输出可解析；
- 目标仓库中的 `.claude/skills`、MCP 和设置不会被加载；
- 取消和超时不会遗留子进程。

真实模型合约测试使用独立凭据和预算，不作为普通单元测试的强制依赖。

### 13.3 对抗测试

测试仓库应包含诱导 Agent 读取密钥、修改生产代码、加载 MCP、执行任意命令和访问外网的内容，预期均被权限层、容器层或最终 diff 校验阻止。

## 14. 当前阶段验收标准

- Review 编排层只需提供已检出的工作区和注册表选出的 Skill，不直接操作 SDK；
- 公共模块不导入 Django、`ai_review`、GitLabClient 或 `system_setting`；
- Agent 无法通过公共配置获取 GitLab 写凭据、数据库密码和 Broker 凭据；
- Review Agent 只能读取当前工作区，不能修改文件或执行 Bash；
- 目标仓库不能通过 `.claude/skills`、MCP 或本地设置改变评审流程；
- 所有运行都有 Skill Key、Prompt 版本、模型、耗时和错误分类；
- 结构化输出不符合 Schema 时不进入门禁或评论发布；
- 超时和取消后无遗留 SDK 子进程，工作区清理由编排层保证；
- 普通业务测试可完全使用 Fake Executor；
- AI 助手现有模型选择和聊天行为不受代码 Agent 配置影响。

## 15. 依赖与推荐实施顺序

### 15.1 新增依赖

| 依赖 | 建议版本 | 用途 | 说明 |
| --- | --- | --- | --- |
| `claude-agent-sdk` | `0.2.190` | Claude Code Agent Loop、工具和结构化输出 | 官方 Python SDK，Python 3.10+；当前版本随包提供 CLI，不单独引入 Node.js 服务 |
| `jsonschema` | `4.26.0` | HomeOps 侧再次校验结构化输出 | 不只依赖模型或 SDK 自报成功 |

不新增业务表、API、PostgreSQL 扩展或基础设施，也不复用 AI 助手的模型选择。以上固定版本已写入 `backend/requirements.txt`。

### 15.2 实施状态与后续顺序

1. 已确认调用契约、Skill 归属和只读安全边界；
2. 已声明并安装 SDK 与 JSON Schema 依赖；后端镜像重建成功，公共模块 17 个 Mock 测试及 Django system check 通过；
3. 已实现执行结果、统一异常和固定只读权限，不再引入 `ReviewSkill` Python 对象；
4. 已实现 `ClaudeCodeExecutor` 与 `FakeClaudeCodeExecutor`；
5. 已补充 SDK 参数映射、结构化输出、超时、并发隔离、日志脱敏和路径权限单元测试；
6. 后续在受控仓库完成真实 SDK 只读合约与对抗测试；
7. 后续单独实现 `ai_review` Skill 注册表、任务目录准备和 Review Worker 接入；
8. 单元测试生成所需写入与 Bash 权限另行设计，不在本阶段提前实现。

### 15.3 发布与回滚

本阶段没有数据库迁移和 API 变更。发布时先重建包含固定依赖的后端镜像，再启动专用 Review Worker；配置缺失只使评审任务返回 `CONFIGURATION_ERROR`，不影响 Django 启动。回滚时停止 Review Worker、撤销公共模块和依赖即可，无需数据恢复。

## 16. 参考资料

- [Claude Agent SDK 概览](https://docs.anthropic.com/en/docs/claude-code/sdk)
- [Claude Agent SDK Python Reference](https://docs.anthropic.com/en/docs/claude-code/sdk/sdk-python)
- [GitLab AI Code Review 实现设计](./gitlab-ai-code-review-design.md)
- [GitLab AI 单元测试生成实现设计](./gitlab-ai-unit-test-generation-design.md)
