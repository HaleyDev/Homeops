# 06 Worker Runtime 与 Runtime Adapter

| 项目 | 内容 |
| --- | --- |
| 文档状态 | Draft |
| 模块定位 | 在 Worker Node 上管理本地 Agent 执行，并用统一接口屏蔽不同 Agent 框架的差异 |
| 关联文档 | [05 Agent Gateway](./05-agent-gateway-worker-protocol.md)、[02 Role 体系](./02-role-system.md)、[07 MCP Server](./07-mcp-server.md) |

## 1. Worker Runtime 职责

Worker Runtime 运行在每一台 Worker Node 上，负责：

- 与 Agent Gateway 建立连接、注册和心跳。
- 接收任务、ACK、按 `execution_id` 幂等去重。
- 选择对应 Runtime Adapter 启动本地执行。
- 将框架特定事件转换为统一执行事件并回传。
- 处理取消、超时和本地异常，上报最终结果。
- 重启后的本地执行对账。

建议的 Worker 端组件：

```text
worker_runtime/
|
+-- client.py            # 与 Gateway 的通信
+-- heartbeat.py         # 心跳与健康信息
+-- dispatcher.py        # 任务接收、ACK、幂等与本地执行管理
+-- event_reporter.py    # 事件与结果回传
+-- runtimes/            # 各 Runtime Adapter
```

## 2. 统一 Adapter 接口

不同 Agent 框架具有不同的 API 和执行机制，Orchestrator 不直接依赖任何一个框架：

```python
class AgentAdapter:
    async def submit_task(self, task):
        """提交任务"""
        ...

    async def get_status(self, execution_id):
        """获取执行状态"""
        ...

    async def cancel_task(self, execution_id):
        """取消执行"""
        ...

    async def stream_events(self, execution_id):
        """获取执行事件"""
        ...

    async def health_check(self):
        """健康检查"""
        ...
```

建议目录：

```text
runtimes/
    base.py
    adk.py
    hermes.py
    claude_code.py
    custom.py
```

每个 Adapter 负责：

- 参数转换。
- 任务提交。
- 执行状态查询。
- 事件转换。
- 取消任务。
- 异常处理。

## 3. Agent Runtime 定位

| Runtime | 主要定位 |
| --- | --- |
| Google ADK | Homeops 原有对话入口和业务 Agent |
| Hermes | 通用任务执行和 Builder 能力 |
| Claude Agent SDK | Architect、Reviewer、Patrol 等专职 Agent |
| Custom Runtime | 未来自研 Agent 或第三方 Agent |

优先复用现有 Runtime 的 API 和执行能力，**不重复实现 Agent 框架本身**。Claude Agent SDK 的执行、权限和审计实践可参考 [Claude Code / Agent SDK 接入设计](../ai-review/claude-code-agent-sdk-design.md)。

## 4. 执行上下文构造

Worker 收到任务后，由 Adapter 将平台契约映射为具体框架调用：

- 使用 Role 的 `system_prompt`、`timeout` 和工具白名单。
- 注入 Task 的 `input_context` 和必要的业务工具入口。
- 限制工作目录和可访问资源，避免任务越权访问整台设备。
- 不将控制平面凭证、其他任务内容或无关密钥注入执行环境。

## 5. 事件模型统一

不同框架的事件粒度不同，Adapter 统一转换为平台事件：

| 平台事件 | 来源示例 |
| --- | --- |
| 执行开始 / 结束 | Runtime 生命周期 |
| 日志 / 文本输出 | 模型输出、标准输出 |
| 工具调用与工具结果 | 框架 Tool 调用事件 |
| 产物创建 | 本地生成文件并保存到 Artifact Service |
| 错误与超时 | 框架异常、取消、超时 |

事件转换不追求保留框架的全部内部细节，优先保证可观测、可审计和可恢复。

## 6. 本地工具与 Local MCP

需要访问设备资源的工具在 Worker Node 上运行 Local MCP Server，例如 Filesystem、Shell、Docker、Git、本地测试和构建工具，详见 [07](./07-mcp-server.md)。

- Worker Runtime 通过本地 MCP 使用设备能力，控制中心不直接访问内网文件系统。
- 工具权限在调用时校验，不能只靠 Prompt 约束。
- 高风险操作需要审批，见 [10](./10-security-and-audit.md)。

## 7. 取消、超时与资源清理

- 取消以 `execution_id` 为单位，Adapter 负责终止对应框架执行。
- 超时由 Worker 根据 Role `timeout` 执行，同时平台侧有独立的超时判定，避免 Worker 失联后任务永远运行。
- 执行结束清理临时工作区和敏感文件；需要保留的输出通过产物上报。
- 长任务执行期间持续发送心跳，避免被误判离线。

## 8. 第一阶段范围

- 优先实现 Hermes Adapter，跑通内网 Worker 的执行闭环。
- Claude Agent SDK Adapter 在 M2 接入，用于 Architect / Reviewer。
- 自研 Custom Runtime 仅预留接口，不在首版实现。
