# 00 整体架构

| 项目 | 内容 |
| --- | --- |
| 方案版本 | V1.0 |
| 文档状态 | Draft，仅完成设计 |
| 文档定位 | 定义全局概念、系统边界、设备规划和端到端流程；字段级设计见各子模块文档 |

## 1. 项目背景

### 1.1 项目现状

Homeops 是一个基于 Python、Django 和 Google ADK 构建的 AI 应用平台，已经具备基础的 Agent 对话和能力扩展能力：

- 基于 Django 的后端服务。
- 基于 Google ADK 的 Agent 应用架构。
- SSE 实时通信机制。
- Agent、SubAgent 及工具调用能力。
- Skills 能力扩展机制。
- 基于 Celery 的异步任务处理。
- AI 生成产物管理方案，计划结合 MinIO 实现文件统一存储。
- Vue 前端交互界面。

随着 Agent 技术的发展，单一 Agent 的能力已经难以满足复杂任务需求。不同 Agent 框架在工具调用、任务执行、上下文管理和运行环境方面存在差异，Agent 也可能部署在云服务器、内网服务器等不同设备上，因此需要在现有 Homeops 基础上建设统一的 Agent 管理与任务调度体系。

### 1.2 建设目标

将 Homeops 从单一 AI 应用平台升级为统一的多 Agent 协作与任务执行平台：

1. 统一管理不同设备上的 Agent。
2. 统一接入不同 Agent Runtime。
3. 建立统一的任务中心，管理所有 Agent 执行任务。
4. 建立 Orchestrator，实现 Agent 发现、能力匹配和任务调度。
5. 建立 Role 体系，将业务职责与 Agent 执行实例解耦。
6. 支持 Agent 主动创建任务。
7. 支持定时巡检和异常自动提单。
8. 支持跨设备任务分发、执行状态回传和结果管理。
9. 通过 MCP 为 Agent 提供统一的业务工具接口。

最终形成一个具备任务管理、Agent 调度、跨设备执行、协作审核和自主巡检能力的系统。

## 2. 核心设计理念

### 2.1 Agent 是执行资源，Role 是业务职责

| 概念 | 含义 | 示例 |
| --- | --- | --- |
| Agent | 实际执行任务的智能体实例，具有具体的 Runtime、运行环境、工具权限和能力 | Hermes Agent、Claude Agent SDK、Google ADK Agent、自研 Python Agent |
| Role | 定义某一类业务职责，描述 Agent 应该承担什么工作 | Architect、Builder、Reviewer、Patrol |

两者不是固定绑定关系：**一个 Agent 可以承担多个 Role，一个 Role 也可以由多个 Agent 承担**。

| Agent | Runtime | 可承担 Role |
| --- | --- | --- |
| Hermes-01 | Hermes | Builder |
| Claude-01 | Claude Agent SDK | Architect、Reviewer |
| ADK-Agent-01 | Google ADK | Architect |
| Patrol-01 | Claude Agent SDK | Patrol |

通过 Role 层解耦，避免系统与某一种 Agent 框架深度绑定。详见 [02 Role 体系](./02-role-system.md)。

### 2.2 所有任务统一进入 Task Center

无论任务来自人工、定时巡检还是 Agent 主动发现，都必须进入统一的 Task Center。**Agent 之间不绕过任务中心直接私下调用**。

```text
人工 / Agent / 定时任务
        ↓
   Task Center
        ↓
   Orchestrator
        ↓
      Agent
        ↓
    执行结果
        ↓
   Task Center
```

统一管理任务状态、执行历史、日志、产物和审核过程。详见 [03 Task Center](./03-task-center.md)。

### 2.3 控制平面与执行平面分离

| 平面 | 职责 | 组成 |
| --- | --- | --- |
| Control Plane | 系统管理和调度，决定任务由谁执行 | Agent Registry、Role Manager、Task Center、Orchestrator、Agent Gateway、MCP Server |
| Worker Node | 实际执行任务 | Worker Runtime、Hermes Runtime、Claude Agent SDK Runtime、本地 MCP Server、本地执行工具 |

控制平面不直接在内网设备上执行 Shell 或访问文件系统；执行平面不自行决定任务归属和调度策略。

## 3. 系统架构

```text
                         Homeops
                            |
          +-----------------+-----------------+
          |                 |                 |
       Web UI            ADK Chat         External API
          |                 |                 |
          +-----------------+-----------------+
                            |
                       Task Center
                            |
                       Orchestrator
                            |
          +-----------------+-----------------+
          |                 |                 |
     Agent Registry    Role Manager      Dispatcher
          |                 |                 |
          +-----------------+-----------------+
                            |
                       Agent Gateway
                            |
             WireGuard Virtual Network
                            |
              +-------------+-------------+
              |                           |
          Cloud Node                  Internal Node
              |                           |
        Worker Runtime              Worker Runtime
              |                           |
       +------+------+             +------+------+
       |      |      |             |      |      |
      ADK  Claude  Python        Hermes Claude  MCP
       |      |      |             |      |      |
       +------+------+             +------+------+
              |                           |
              +-------------+-------------+
                            |
                      Execution Events
                            |
                       Task Center
                            |
                   Logs / Artifacts / Results
```

### 3.1 模块清单

| 模块 | 主要职责 | 详细设计 |
| --- | --- | --- |
| Agent Registry | Agent 和 Node 注册、能力管理、状态管理 | [01](./01-node-and-agent-registry.md) |
| Role Manager | 角色定义、Prompt、Skills、Tools、权限管理 | [02](./02-role-system.md) |
| Task Center | 任务创建、状态管理、执行记录、产物管理 | [03](./03-task-center.md) |
| Orchestrator | Agent 选择、任务调度、执行协调 | [04](./04-orchestrator.md) |
| Agent Gateway | Worker 注册、认证、任务投递、事件回传 | [05](./05-agent-gateway-worker-protocol.md) |
| Worker Runtime | 连接控制中心，执行和管理本地 Agent | [06](./06-worker-runtime-adapters.md) |
| Runtime Adapter | 屏蔽不同 Agent 框架之间的接口差异 | [06](./06-worker-runtime-adapters.md) |
| MCP Server | 为 Agent 提供 Homeops 业务能力 | [07](./07-mcp-server.md) |
| Patrol | 定时巡检、异常发现、自动提单 | [08](./08-patrol.md) |
| Artifact Service | 统一管理任务生成的文件和产物 | [09](./09-artifact-service.md) |

## 4. 跨设备运行架构

### 4.1 设备规划

当前生产环境包含一台云服务器、一台内网服务器和一台开发笔记本。云服务器和内网服务器已通过 WireGuard 建立虚拟局域网；笔记本只作为独立开发环境，不加入生产 Agent 集群。

| 设备 | 定位 | 主要职责 |
| --- | --- | --- |
| 云服务器 | Control Plane + Worker Node | Homeops 核心服务、任务调度、部分 Agent 执行 |
| 内网服务器 | Worker Node | Hermes、Claude Agent SDK、本地工具执行 |
| 开发笔记本 | Development Environment | 代码开发、调试和测试，不接收生产任务 |

### 4.2 Node 与 Agent 的关系

Node 表示一台实际运行 Agent Runtime 的设备，一个 Node 可以运行多个 Agent，Agent 通过 Role 绑定承担业务职责：

```text
Node
  |
  +-- Agent A
  |     |
  |     +-- Role: Builder
  |
  +-- Agent B
        |
        +-- Role: Reviewer
```

### 4.3 Worker 通信与可靠性原则

- 采用 **Worker 主动连接 Control Plane** 的方式，避免控制平面直接访问内网设备。
- 通信方式初期在 HTTPS / WebSocket / Streamable HTTP 中选型，详见 [05](./05-agent-gateway-worker-protocol.md)。
- **任务必须先持久化到数据库，再进行通知**，不能仅依赖 WebSocket 消息保存任务。
- 初期采用**至少一次投递**语义，结合 Execution ID、幂等处理和任务 ACK，避免把消息传递误认为任务只执行一次。
- 必须处理 Worker 离线、投递失败、ACK 超时、执行超时、执行中断、重复投递、结果重复上报和 Worker 重启恢复，详见 [04](./04-orchestrator.md) 与 [05](./05-agent-gateway-worker-protocol.md)。

## 5. 端到端任务生命周期

```text
用户提出目标
      |
Homeops 接收需求（Web UI / ADK Chat / External API）
      |
Task Center 创建任务（持久化 Task）
      |
Orchestrator 进行调度
      |
选择合适的 Role 和 Agent（创建并持久化 Execution）
      |
跨设备 Worker 执行（注册 → 心跳 → 接收任务 → ACK）
      |
收集日志、事件和产物（事件回传 + Artifact Service）
      |
Reviewer / 人工验收
      |
Task Center 归档
      |
Homeops 返回最终结果
```

关键区分：

- **Task 状态与 TaskExecution 状态分离**。Task 可以处于 Review，而对应 Execution 已经 Succeeded。
- **Agent 执行成功不等于任务完成**。执行成功、验收通过、人工确认完成是三个独立语义，涉及代码修改和生产操作的任务保留 Reviewer 或人工审批环节。
- **产物与对话内容分离**。任务产物进入 Artifact Service，不混入普通 ADK 聊天消息。

## 6. 数据与基础设施总览

| 组件 | 用途 |
| --- | --- |
| PostgreSQL | Task、Agent、Node、Role 等业务数据 |
| Redis | 缓存、任务协调、临时状态 |
| Celery | 异步任务和定时调度 |
| MinIO | AI 产物、日志附件和文件存储 |
| SSE / WebSocket | 前端实时事件反馈 |
| WireGuard | 云端和内网设备之间的安全网络 |

基础设施与目录规划详见 [11](./11-infrastructure-and-project-layout.md)。

## 7. 开发路线摘要

优先跑通核心闭环，不一开始实现完整的自主协作系统。详细范围与验收标准见 [12](./12-roadmap.md)。

| 里程碑 | 目标 | 预计投入 |
| --- | --- | --- |
| M1 跨设备任务调度 MVP | 从创建任务到远程 Agent 执行再到结果回传的完整闭环 | 6–8 周，约 55–75 小时 |
| M2 多角色协作 | 不同 Agent 承担不同职责，通过任务中心协作 | 累计 12–14 周 |
| M3 自主巡检与稳定性 | 持续运行、主动发现问题、异常恢复 | 累计 16–22 周 |

时间按个人业余开发、每周约 10–12 小时估算，实际取决于现有代码复用程度和联调复杂度。

## 8. 第一阶段范围控制

第一阶段最容易出现的问题是过度设计，明确暂不实现：

- 复杂的 Agent 自主协商。
- 多 Agent 共享长期记忆。
- 自动生成和修改 Role。
- 自动扩缩容。
- 复杂的动态成本优化。
- 大规模分布式任务编排。
- 完整的可视化工作流编辑器。

**第一阶段只解决一个问题：让云端 Homeops 能够可靠地调度内网 Hermes 执行任务，并把执行过程和结果完整地收回来。**

## 9. 关键设计决策与待确认事项

### 9.1 已确定决策

| 主题 | 决策 |
| --- | --- |
| 任务入口 | 所有任务统一进入 Task Center，Agent 不私下互调 |
| 职责解耦 | Role 定义业务职责，Agent 是执行资源，多对多绑定 |
| 平面划分 | Control Plane 调度，Worker Node 执行 |
| 设备接入 | Worker 主动连接 Agent Gateway，经 WireGuard 网络 |
| 任务持久化 | 先写库再通知，Execution 独立记录每次执行 |
| 投递语义 | 至少一次投递 + ACK + 幂等 |
| 调度方式 | 第一阶段规则调度，不引入自主协商和动态规划 |
| 业务工具 | MCP 提供工具，Service 层实现业务逻辑，MCP 不代替 Orchestrator |
| 巡检提单 | Inspection 与 Task 分离，异常指纹去重 |
| 巡检权限 | Patrol 初期只读，修复由 Builder 执行并按风险审批 |
| 产物存储 | 文件在 MinIO，元数据在 PostgreSQL，与对话内容分离 |

### 9.2 待确认事项

| 事项 | 说明 | 归属文档 |
| --- | --- | --- |
| Worker 通信协议 | WebSocket 长连接与 Streamable HTTP 的最终选型 | [05](./05-agent-gateway-worker-protocol.md) |
| Worker 身份凭证形式 | 预共享 Token、短期凭证或证书的具体组合 | [10](./10-security-and-audit.md) |
| 后端模块落地边界 | 新模块与现有 Django App 的划分和目录位置 | [11](./11-infrastructure-and-project-layout.md) |
| 对话产物与任务产物的存储复用方式 | 共用 MinIO 适配层还是分库分桶 | [09](./09-artifact-service.md) |
| 前端任务页面与现有 AI 助手页面的关系 | 新增路由还是复用现有页面区域 | [03](./03-task-center.md) |
