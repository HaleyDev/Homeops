# Homeops 多 Agent 协作与跨设备任务调度平台设计文档

| 项目 | 内容 |
| --- | --- |
| 项目名称 | Homeops |
| 方案版本 | V1.0 |
| 文档类型 | 技术架构设计方案 |
| 文档状态 | Draft，仅完成设计，尚未实施业务代码、迁移或部署变更 |
| 核心方向 | 多 Agent 协作、统一任务调度、跨设备执行、Agent Runtime 统一管理 |

## 1. 文档结构

本方案按「整体架构 + 子模块」拆分。`00` 为总览，定义全局概念、边界和阶段目标；其余文档各自负责一个子模块的详细设计，不再在总览中重复展开。

| 文档 | 内容 | 主要读者 |
| --- | --- | --- |
| [00 整体架构](./00-architecture-overview.md) | 背景、目标、核心理念、系统架构、设备规划、端到端流程、阶段路线 | 所有人，首先阅读 |
| [01 Node 与 Agent Registry](./01-node-and-agent-registry.md) | Node 设备模型、Agent 注册、能力声明、状态与心跳 | 后端、Worker |
| [02 Role 体系](./02-role-system.md) | Role 定义、配置、Role 与 Agent 绑定、工具权限与执行策略 | 后端、Agent 配置 |
| [03 Task Center](./03-task-center.md) | Task、TaskExecution、事件、评论、产物、任务关系与协作工作流 | 后端、前端 |
| [04 Orchestrator 调度中心](./04-orchestrator.md) | 调度流程、Agent 选择策略、可靠性与重试、调度扩展 | 后端 |
| [05 Agent Gateway 与 Worker 通信协议](./05-agent-gateway-worker-protocol.md) | Worker 注册认证、心跳、任务投递、ACK、事件与结果回传、恢复 | 后端、Worker |
| [06 Worker Runtime 与 Runtime Adapter](./06-worker-runtime-adapters.md) | Worker 端组件、统一 Adapter 接口、ADK / Hermes / Claude Agent SDK 接入 | Worker、后端 |
| [07 MCP Server](./07-mcp-server.md) | 中心化与本地 MCP、工具清单、MCP 与 Service 层关系 | 后端、Worker |
| [08 Patrol 定时巡检](./08-patrol.md) | 巡检类型、执行流程、Inspection 与 Task 分离、异常指纹去重 | 后端、Agent |
| [09 Artifact Service 产物管理](./09-artifact-service.md) | 任务产物元数据、MinIO 存储、下载入口、与对话产物的关系 | 后端、前端 |
| [10 安全与审计](./10-security-and-audit.md) | 身份认证、分层权限、高风险操作审批、审计记录 | 后端、Worker |
| [11 基础设施与项目结构](./11-infrastructure-and-project-layout.md) | 存储与中间件、设备角色、目录规划、部署边界 | 后端、运维 |
| [12 开发路线与里程碑](./12-roadmap.md) | M1 / M2 / M3 范围、验收标准、投入估算与范围控制 | 所有人 |

## 2. 推荐阅读顺序

- **了解方案全貌**：`00` → `12`。
- **实施 M1 跨设备调度闭环**：`00` → `01` → `03` → `04` → `05` → `06` → `11`。
- **实施 M2 多角色协作**：`02` → `07` → `09` → `03`（协作工作流与验收）。
- **实施 M3 自主巡检与稳定性**：`08` → `10` → `04`（恢复与重试）。

## 3. 与现有方案的关系

| 现有文档 | 关系 |
| --- | --- |
| [ADK 与前端 SSE 对话现状](../adk-sse-chat-current-state.md) | 现有 ADK 对话入口是人工提单和结果反馈的入口，本方案不替换该链路 |
| [ADK Skills 集成设计](../adk-skills-integration-design.md) | Role 的 Skills 与工具能力可复用现有 Skills 机制 |
| [AI 助手产物管理与 SSE 独立推送设计](../ai-assistant-artifact-management-design.md) | 提供 MinIO 存储、产物鉴权下载等基础思路；任务产物的归属模型见 [09](./09-artifact-service.md) |
| [Claude Code / Agent SDK 接入设计](../ai-review/claude-code-agent-sdk-design.md) | Claude Agent SDK Runtime 的执行、权限和审计实践可作为 Adapter 实现参考 |
| [GitLab AI Code Review 实现设计](../ai-review/gitlab-ai-code-review-design.md) | CI 巡检、项目与构建信息工具可复用其 GitLab 接入能力 |

## 4. 文档维护约定

- 子模块文档中的字段、状态和接口为该模块的契约来源；总览只保留概念和流程，不复制字段表。
- 跨模块结论（例如「任务先持久化再投递」「Task 状态与 Execution 状态分离」）只在所属模块详细说明，其他模块引用而不另立一套定义。
- 尚未定稿的选型统一标记为「待确认」，不在不同文档中给出互相矛盾的默认值。
