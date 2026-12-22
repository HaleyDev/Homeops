# 01 Node 与 Agent Registry

| 项目 | 内容 |
| --- | --- |
| 文档状态 | Draft |
| 模块定位 | 统一管理执行设备（Node）和 Agent 实例，为 Orchestrator 提供可调度的执行资源视图 |
| 关联文档 | [00 整体架构](./00-architecture-overview.md)、[04 Orchestrator](./04-orchestrator.md)、[05 Agent Gateway](./05-agent-gateway-worker-protocol.md) |

## 1. 职责与边界

Agent Registry 负责：

- Node 注册、设备信息登记、在线状态维护。
- Agent 注册、Runtime 信息、能力声明和并发上限管理。
- 心跳接收与离线判定。
- 向 Orchestrator 提供「哪些 Agent 在线、能做什么、当前负载多少」的查询能力。

Agent Registry 不负责：

- 决定任务分配给哪个 Agent（Orchestrator 职责）。
- 定义业务职责和 Prompt（Role Manager 职责）。
- 实际执行 Agent（Worker Runtime 职责）。

## 2. Node 管理模型

Node 表示一台实际运行 Agent Runtime 的设备。一个 Node 可以运行多个 Agent。

### 2.1 Node 信息

| 字段 | 说明 |
| --- | --- |
| `node_id` | Node 唯一标识 |
| `node_name` | Node 名称 |
| `hostname` | 主机名 |
| `operating_system` | 操作系统 |
| `architecture` | CPU 架构 |
| `ip_address` | WireGuard 虚拟网内地址 |
| `status` | 当前状态 |
| `last_heartbeat` | 最近心跳时间 |
| `runtime_versions` | 设备上各 Runtime 版本信息 |
| `capabilities` | 设备级能力，如 Docker、GPU、特定工具链 |
| `registered_at` | 注册时间 |

### 2.2 Node 状态

| 状态 | 含义 |
| --- | --- |
| `Online` | 心跳正常，可接收任务 |
| `Offline` | 心跳丢失或主动断开，不可调度 |
| `Unhealthy` | 心跳存在但设备健康检查异常，暂停新任务分配 |
| `Maintenance` | 人工标记维护，不分配新任务，已有任务按恢复策略处理 |

### 2.3 设备角色

| 设备 | Node 定位 |
| --- | --- |
| 云服务器 | Control Plane + Worker Node |
| 内网服务器 | Worker Node |
| 开发笔记本 | 开发环境，不注册为生产 Node，不接收生产任务 |

## 3. Agent 信息模型

### 3.1 Agent 字段

| 字段 | 说明 |
| --- | --- |
| `agent_id` | Agent 唯一标识 |
| `agent_name` | Agent 名称 |
| `node_id` | 所属 Node |
| `runtime_type` | Runtime 类型，如 `hermes`、`claude_agent_sdk`、`adk`、`custom` |
| `runtime_version` | Runtime 版本 |
| `status` | 当前状态 |
| `capabilities` | 能力列表 |
| `concurrency_limit` | 最大并发执行数 |
| `current_running` | 当前执行中的 Execution 数量 |
| `last_heartbeat` | 最近心跳时间 |
| `config` | Agent 配置，如工作目录、可用工具、环境标识 |

### 3.2 Agent 状态

| 状态 | 含义 |
| --- | --- |
| `Registered` | 已注册但尚未上线 |
| `Online` | 在线且有空闲并发，可调度 |
| `Busy` | 在线但已达到并发上限，不再分配新任务 |
| `Offline` | 所在 Node 离线或 Agent 进程退出 |
| `Unhealthy` | 心跳或健康检查异常 |
| `Disabled` | 人工禁用，保留配置但不可调度 |

### 3.3 能力声明

Agent 注册时声明自身能力，Orchestrator 据此与 Role 要求匹配：

```json
{
  "agent_id": "hermes-01",
  "runtime_type": "hermes",
  "capabilities": [
    "code_edit",
    "shell_execution",
    "git_operation",
    "unit_test",
    "project_build"
  ]
}
```

能力声明的管理原则：

- 能力使用稳定的字符串标识，由平台预定义词汇表，避免同一能力多种写法。
- 能力声明不代表授权，真正的工具权限在 Role 与 Tool 层校验，见 [10 安全与审计](./10-security-and-audit.md)。
- Agent 上线时上报能力；能力变化需要重新上报，调度侧不缓存长期静态副本。

## 4. 注册与心跳

```text
Worker 启动
   |
向 Agent Gateway 注册（携带身份凭证）
   |
Gateway 验证身份并登记 Node
   |
登记 Node 上的 Agent 与 capabilities
   |
定期心跳（Node + Agent 状态、负载、Runtime 版本）
   |
进入可调度资源池
```

- 注册、认证和报文细节见 [05 Agent Gateway 与 Worker 通信协议](./05-agent-gateway-worker-protocol.md)。
- 心跳用于状态维护，不承担任务结果传输；任务与结果必须落库。
- `current_running` 以 Execution 记录为准进行对账，心跳上报值只作为参考，避免 Worker 重启后计数漂移。

## 5. 离线与恢复

| 场景 | Registry 处理 | 调度侧配合 |
| --- | --- | --- |
| 心跳超时 | Node 标记 `Offline`，其 Agent 标记 `Offline` | 未 ACK 的 Execution 重新进入调度；已 ACK 任务按 [04](./04-orchestrator.md) 的中断策略处理 |
| 健康检查失败 | 标记 `Unhealthy`，保留最后状态 | 不分配新任务，不强制删除执行历史 |
| 人工维护 | 标记 `Maintenance` | 停止新分配，等待已有任务结束或转移 |
| Worker 重启重连 | 复用原 `node_id` / `agent_id` 恢复登记，更新心跳 | Worker 上报本地仍在执行的任务，进行 Execution 对账 |

Registry 不因为一次心跳丢失就删除 Node 或 Agent 记录；状态变更保留历史，便于审计和排障。

## 6. 对 Orchestrator 的查询接口

Orchestrator 选择 Agent 时依赖以下信息，不由 Registry 做最终决策：

1. 指定 Role 绑定的 Agent 列表。
2. Agent 的 `capabilities` 是否覆盖 Role 的 `required_capabilities`。
3. Agent 与 Node 的状态是否为可调度。
4. `current_running` 与 `concurrency_limit` 的剩余容量。
5. Agent 的项目 / 仓库权限范围。

## 7. 第一阶段范围

- 只支持少量静态配置的 Node 和 Agent，不做自动扩缩容。
- 不做复杂负载预测和成本模型，只维护并发数与在线状态。
- 不做跨集群、多控制平面的 Registry 同步。
