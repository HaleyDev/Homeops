# 05 Agent Gateway 与 Worker 通信协议

| 项目 | 内容 |
| --- | --- |
| 文档状态 | Draft |
| 模块定位 | 控制平面与 Worker Node 之间的唯一通信入口，负责注册认证、任务投递和事件回传 |
| 关联文档 | [01 Agent Registry](./01-node-and-agent-registry.md)、[04 Orchestrator](./04-orchestrator.md)、[06 Worker Runtime](./06-worker-runtime-adapters.md)、[10 安全与审计](./10-security-and-audit.md) |

## 1. 通信模型

采用 **Worker 主动连接 Control Plane**：

1. Worker 启动。
2. Worker 使用预先配置的身份凭证向 Agent Gateway 注册。
3. Gateway 验证身份并登记 Node。
4. Worker 定期发送心跳。
5. Worker 获取可执行任务。
6. Worker ACK 确认任务。
7. Worker 调用本地 Runtime 执行。
8. Worker 持续回传执行事件。
9. Worker 上报最终执行结果。

控制平面不反向连接内网 Worker 的端口，Worker 只需要能够访问 Gateway。

## 2. 协议选型（待确认）

初期候选：HTTPS / WebSocket / Streamable HTTP，根据任务投递和事件流需求确定。

| 方案 | 优势 | 代价 |
| --- | --- | --- |
| HTTPS 轮询 + 上报 | 实现简单、穿透性好、易恢复 | 实时性较差，长任务事件延迟高 |
| WebSocket 长连接 | 双向实时、投递和事件同通道 | 需要处理重连、连接状态和多实例绑定 |
| Streamable HTTP | 流式回传自然，易于与 HTTP 鉴权整合 | 双向投递需要额外的请求或通道约定 |

无论选择哪种协议，以下约束不变：

- 任务与结果以数据库为准，连接断开不影响任务存续。
- 所有报文携带 `node_id`、身份凭证和必要的幂等标识。
- 重连后通过查询和对账恢复状态，不依赖重放连接历史。

## 3. 注册与认证

- 每个 Node、Agent 都有独立身份，见 [10](./10-security-and-audit.md)。
- 注册时上报 Node 信息、Runtime 版本、Agent 列表和能力声明。
- Gateway 验证通过后登记 Node 与 Agent，状态进入 `Online`。
- 认证失败不创建可调度资源，记录安全日志。
- Worker 凭证不下发到前端，不出现在任务上下文和产物中。

## 4. 心跳

心跳内容建议包含：

- `node_id`、时间戳。
- Node 状态与基础健康信息。
- 各 Agent 状态、`current_running`、Runtime 版本。
- 本地仍在执行中的 `execution_id` 列表，用于重启对账。

心跳超时的状态流转见 [01](./01-node-and-agent-registry.md)。心跳不是结果通道，执行结果必须单独上报并落库。

## 5. 报文契约（草案）

以下为逻辑报文，不绑定具体传输协议；字段命名在实施时统一。

### 5.1 任务投递

```json
{
  "type": "task_dispatch",
  "execution_id": "execution-001",
  "task_id": "task-001",
  "agent_id": "hermes-01",
  "role_id": "builder",
  "input_context": {},
  "timeout": 1800,
  "attempt": 1
}
```

### 5.2 Worker ACK

```json
{
  "type": "task_ack",
  "execution_id": "execution-001",
  "node_id": "internal-node",
  "agent_id": "hermes-01",
  "accepted": true
}
```

### 5.3 执行事件

```json
{
  "type": "execution_event",
  "execution_id": "execution-001",
  "sequence": 12,
  "event_type": "log",
  "payload": {},
  "occurred_at": "..."
}
```

### 5.4 结果上报

```json
{
  "type": "execution_result",
  "execution_id": "execution-001",
  "status": "succeeded",
  "result": {},
  "artifacts": [],
  "error_message": null
}
```

约束：

- `execution_id` 贯穿投递、ACK、事件和结果，是幂等和审计主键。
- 事件携带递增 `sequence`，便于检测丢失和乱序；具体是否要求严格有序在实施时确定。
- 产物通过 Artifact Service 保存后只上报引用，不在事件流中传大文件正文。

## 6. 断线与恢复

| 场景 | Worker 行为 | Gateway / 控制平面行为 |
| --- | --- | --- |
| 连接断开 | 停止接收新任务，保留本地执行状态，尝试重连 | 心跳超时后标记离线，任务不删除 |
| 重连 | 重新注册或恢复会话，上报本地执行清单 | 对照 Execution 记录，识别仍在执行、需重报结果或需判失败的任务 |
| 重启后本地无执行记录 | 如实上报空清单 | 将原执行标记中断并按策略重试 |
| 结果上报失败 | 本地暂存结果并重试 | 重复结果幂等处理，不重复推进 Task |

Worker 本地暂存结果的介质与保留时长在实施时确定；平台侧不能假设 Worker 一定能长期保存。

## 7. 与前端实时事件的关系

Worker → Gateway → Task Center 的执行事件是任务执行链路；Task Center → 前端的 SSE / WebSocket 是展示链路。两者分离：

- 前端断开不影响 Worker 执行和结果落库。
- 前端重连后通过 Task / Execution 查询恢复，不要求 Worker 重发全部历史。
