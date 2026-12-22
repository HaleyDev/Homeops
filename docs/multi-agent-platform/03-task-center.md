# 03 Task Center

| 项目 | 内容 |
| --- | --- |
| 文档状态 | Draft |
| 模块定位 | 平台核心业务模块，统一管理任务生命周期、执行历史、沟通、产物和验收 |
| 关联文档 | [00 整体架构](./00-architecture-overview.md)、[04 Orchestrator](./04-orchestrator.md)、[07 MCP Server](./07-mcp-server.md)、[08 Patrol](./08-patrol.md)、[09 Artifact Service](./09-artifact-service.md) |

## 1. 设计原则

1. 所有需要 Agent 执行的工作都进入 Task Center，来源不限。
2. Task 与 TaskExecution 分离，执行历史不被覆盖。
3. Agent 执行成功、任务验收通过、人工确认完成是不同语义。
4. 产物通过 TaskArtifact 关联，不写入聊天正文。
5. Agent 之间通过任务和评论协作，不绕过 Task Center 私下调用。

## 2. 任务来源

| 来源 | 流程 |
| --- | --- |
| 人工提单 | 用户通过 Homeops 对话框提出任务，ADK 理解用户意图后调用 Task Service 创建任务 |
| Agent 主动提单 | Patrol 或其他 Agent 在执行过程中发现问题，通过 MCP Tool 或内部 Service 创建任务 |
| 定时任务 | Celery Beat 触发巡检任务，Patrol 执行检查，发现异常后创建工单 |

三种来源最终都调用同一个 Task Service，不各自实现一套任务创建逻辑。

## 3. Task 数据模型

| 字段 | 说明 |
| --- | --- |
| `task_id` | 任务 ID |
| `title` | 任务标题 |
| `description` | 任务描述 |
| `source_type` | 来源类型：`manual` / `agent` / `schedule` |
| `source_agent_id` | 发起任务的 Agent，人工提单时为空 |
| `role_id` | 目标 Role |
| `assignee_agent_id` | 当前执行 Agent |
| `priority` | 优先级 |
| `status` | 任务状态 |
| `input_context` | 任务上下文，供执行和 Agent 切换时使用 |
| `acceptance_criteria` | 验收标准 |
| `result` | 最终结果 |
| `created_at` | 创建时间 |
| `completed_at` | 完成时间 |

`input_context` 用于承载跨 Agent 交接所需的业务上下文；大文件和日志不直接写入该字段，而是通过产物关联。

## 4. Task 状态机

| 状态 | 含义 |
| --- | --- |
| `Open` | 待处理，尚未分配执行 Agent |
| `Assigned` | 已分配，等待 Worker 接收 |
| `In Progress` | 执行中 |
| `Review` | 待审核，执行已产出结果 |
| `Completed` | 已完成，验收通过 |
| `Failed` | 失败，重试耗尽或不可恢复 |
| `Blocked` | 阻塞，等待外部条件或人工处理 |
| `Cancelled` | 已取消 |
| `Reopened` | 重新打开，验收不通过或问题复现 |

典型流转：

```text
Open → Assigned → In Progress → Review → Completed
                     |             |
                     |             +→ Reopened → Assigned（退回 Builder）
                     |
                     +→ Failed / Blocked / Cancelled
```

**Task 状态与 TaskExecution 状态必须分离**：Task 处于 `Review` 时，对应 Execution 已经是 `Succeeded`；Execution 失败重试期间，Task 可以保持 `In Progress` 而不是在 `Failed` 与执行中之间反复跳转。

## 5. TaskExecution

每次实际执行都独立记录，不能在同一个 Task 中反复覆盖执行信息。

| 字段 | 说明 |
| --- | --- |
| `execution_id` | 执行 ID |
| `task_id` | 关联 Task |
| `agent_id` | 执行 Agent |
| `node_id` | 执行设备 |
| `runtime_type` | Runtime 类型 |
| `status` | 执行状态 |
| `started_at` | 开始时间 |
| `finished_at` | 结束时间 |
| `error_message` | 错误信息 |
| `result` | 执行结果 |

Execution 状态至少覆盖：待投递、待 ACK、执行中、成功、失败、取消、超时；具体取值与 ACK、超时处理见 [04](./04-orchestrator.md) 和 [05](./05-agent-gateway-worker-protocol.md)。

一个 Task 可以有多个 Execution：

```text
Task-001
  |
  +-- Execution-001
  |     |
  |     +-- Failed
  |
  +-- Execution-002
        |
        +-- Succeeded
```

Execution 是投递幂等、事件回传、产物关联和审计的基本单位。

## 6. 关联数据模型

| 模型 | 用途 |
| --- | --- |
| `TaskEvent` | 记录任务状态变化和执行事件，形成可回放的时间线 |
| `TaskComment` | 记录人工和 Agent 的沟通内容，包含审核意见和退回原因 |
| `TaskArtifact` | 记录任务生成的文档、代码、日志和其他文件，见 [09](./09-artifact-service.md) |
| `TaskRelation` | 记录父子任务、依赖关系 |

`TaskEvent` 同时服务于前端实时展示和事后审计；`TaskComment` 用于人和 Agent 的协作语义，不与执行日志混用。

## 7. 任务协作工作流

多 Agent 协作不是让 Agent 互相聊天，而是围绕 Task Center 形成有状态的工作流。

### 7.1 典型开发任务

用户提出：「检查 Homeops 最近的代码变更，发现问题后进行修复并运行测试。」

```text
User
 |
ADK
 |
Create Task
 |
Architect
 |
Analyze & Break Down
 |
Task Center
 |
Builder
 |
Code Modification
 |
Run Tests
 |
Reviewer
 |
Review Result
 |
 +------------------+
 |                  |
Pass               Fail
 |                  |
Complete       Return to Builder
 |
Task Completed
 |
Report to User
```

### 7.2 任务拆分

复杂任务可以拆分为多个子任务：

```text
Task: 完成某个模块的重构
  |
  +-- Subtask 1: 分析当前架构
  +-- Subtask 2: 制定重构方案
  +-- Subtask 3: 实施代码修改
  +-- Subtask 4: 执行自动化测试
  +-- Subtask 5: 代码审核
```

- 父任务负责整体进度，子任务由 Orchestrator 分配给合适的 Agent。
- 子任务通过 `TaskRelation` 关联，父子状态联动规则在实施时明确（例如全部子任务完成后父任务才进入 Review）。
- 第一阶段可以先支持单层父子任务，不做多层复杂依赖图调度。

### 7.3 结果验收

| 层次 | 判定者 | 含义 |
| --- | --- | --- |
| Agent 执行成功 | Worker / Runtime | Execution 正常结束并返回结果 |
| 任务验收通过 | Reviewer 或验收规则 | 结果满足 `acceptance_criteria` |
| 人工确认完成 | 用户 | 涉及代码修改、生产环境操作时的最终确认 |

涉及代码修改、生产环境操作的任务，保留 Reviewer 或人工审批环节；审批与权限要求见 [10](./10-security-and-audit.md)。

## 8. 任务创建与查询接口

Task Service 是唯一的业务入口，同时被 ADK 对话、MCP Tool、Patrol 和前端 API 复用：

- 创建任务、创建子任务。
- 查询任务详情与列表。
- 更新任务状态、分配 Agent。
- 提交执行结果、追加评论。
- 查询 Execution 历史、事件时间线和产物列表。

MCP 工具只是这些能力的对外封装，不重复实现业务逻辑，见 [07](./07-mcp-server.md)。

## 9. 前端展示要求（待确认落地位置）

- 任务列表：状态、优先级、Role、执行 Agent、Node、更新时间。
- 任务详情：描述、验收标准、Execution 历史、事件时间线、评论、产物。
- 执行过程：复用平台现有 SSE 实时反馈能力，展示事件流而非只显示最终状态。
- 审核操作：通过、退回、取消、重新打开，并记录操作人。
- 产物区与 ADK 聊天内容分离展示。

前端是新增独立路由还是复用现有 AI 助手页面区域，属于待确认事项，不影响本模块数据契约。

## 10. 第一阶段范围

- 支持人工提单到执行结果回传的最小闭环。
- 支持多次 Execution 和基础事件记录。
- 子任务、Reviewer 审核流和 Agent 主动提单在 M2 / M3 完整展开，见 [12](./12-roadmap.md)。
