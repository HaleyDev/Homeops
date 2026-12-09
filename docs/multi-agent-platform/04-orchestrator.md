# 04 Orchestrator 调度中心

| 项目 | 内容 |
| --- | --- |
| 文档状态 | Draft |
| 模块定位 | 决定任务由谁执行、在哪里执行，并管理执行过程的可靠性 |
| 关联文档 | [01 Agent Registry](./01-node-and-agent-registry.md)、[02 Role 体系](./02-role-system.md)、[03 Task Center](./03-task-center.md)、[05 Agent Gateway](./05-agent-gateway-worker-protocol.md) |

## 1. 职责边界

Orchestrator 负责：

- 分析任务目标 Role，筛选可用 Agent。
- 创建 Execution，触发投递并跟踪 ACK。
- 监控执行、处理超时和失败、决定重试或切换 Agent。
- 汇总执行结果，推动 Task 状态流转。

Orchestrator 不负责：

- 实现 Agent 的具体执行逻辑（Worker Runtime / Runtime Adapter）。
- 提供业务工具（MCP Server）。
- 直接操作内网设备的 Shell、文件系统或 Docker。

## 2. 调度流程

```text
Task Created
     |
Analyze Task
     |
Determine Target Role
     |
Query Available Agents
     |
Check Agent Status
     |
Check Capabilities
     |
Check Permissions
     |
Check Node Status
     |
Check Concurrency
     |
Select Agent
     |
Create Execution（持久化）
     |
Dispatch Task
     |
Wait ACK
     |
Monitor Execution
     |
Collect Result
```

**顺序约束：先持久化 Task 和 Execution，再发送投递通知。** 消息通道只负责唤醒和传输，不是任务的存储介质。

## 3. Agent 选择策略

第一阶段采用规则调度，按顺序检查：

1. Role 是否匹配。
2. Agent 能力是否满足 `required_capabilities`。
3. Agent 是否在线。
4. Node 是否健康。
5. 当前 Agent 负载。
6. 项目和仓库权限。
7. 并发限制。

暂时不引入复杂的自主协商和动态规划算法。候选为空时，Task 保持 `Open` 或进入 `Blocked`，并记录不可调度原因，而不是随意降级到不满足权限的 Agent。

## 4. 任务可靠性

### 4.1 标准投递链路

```text
Task Created
     |
Persist Task
     |
Create Execution
     |
Dispatch Event
     |
Worker Receive
     |
Worker ACK
     |
Execute
     |
Report Events
     |
Report Result
```

### 4.2 投递语义

初期采用**至少一次投递**，依靠以下机制收敛重复：

- `execution_id` 作为执行和上报的幂等键。
- Worker ACK 确认已接收，ACK 超时触发重新投递或重新调度。
- Worker 对同一 `execution_id` 的重复投递去重，不重复启动第二个本地执行。
- 结果重复上报时以首次有效结果为准，后续上报记录事件但不覆盖结果。

### 4.3 异常场景

| 场景 | 处理原则 |
| --- | --- |
| Worker 离线 | 未 ACK 的 Execution 重新进入调度；已 ACK 的执行标记异常并等待恢复或重试 |
| 任务投递失败 | 记录投递失败事件，按重试策略重新投递，不丢失 Task |
| ACK 超时 | 不假设 Worker 未收到；重新投递必须幂等，必要时先查询 Worker 状态 |
| 执行超时 | 按 Role `timeout` 终止执行，记录超时原因，进入重试或失败流程 |
| Worker 执行中断 | 保留已回传事件与产物，Execution 标记中断，由恢复或重试策略接管 |
| 重复投递 | Worker 按 `execution_id` 去重，控制平面不创建重复 Execution |
| 结果重复上报 | 幂等处理，不重复推动 Task 状态流转 |
| Worker 重启 | 重启后对账本地执行与平台 Execution，决定继续、重报结果或标记失败 |

### 4.4 重试与 Agent 切换

- 重试次数来自 Role 的 `retry_policy`，例如 `max_retries: 2`。
- 每次重试创建新的 Execution，保留失败历史。
- M2 起支持失败后切换同 Role 的其他 Agent；切换时必须携带 Task 上下文和已有产物，避免从零开始。
- 权限或验收不通过不属于可自动重试的执行故障，应进入人工或审核流程。

## 5. 执行监控与结果收集

- Worker 持续回传执行事件，Orchestrator 写入 TaskEvent 并更新 Execution 状态。
- 最终结果与产物引用写回 Task，产物正文进入 Artifact Service。
- 执行完成后不直接把 Task 标记为 Completed，需要审核的任务进入 `Review`，见 [03](./03-task-center.md)。
- 监控数据保留执行耗时、失败原因、重试次数和执行 Node，支撑后续审计和巡检。

## 6. 调度策略扩展

后续可以增加：

- 优先级调度。
- 负载均衡。
- 执行成本控制。
- 人工指定 Agent。
- 故障转移。
- 多 Agent 并行执行。
- 任务依赖管理。

这些扩展不改变「Task / Execution 先持久化、至少一次投递、执行与任务状态分离」的基础约束。

## 7. 第一阶段范围

- 只实现单任务、单 Execution 链路的规则调度与结果回收。
- 支持 Worker 离线不丢任务、ACK 超时和基础重试。
- 不做多 Agent 并行编排、复杂依赖图和自动成本优化。
