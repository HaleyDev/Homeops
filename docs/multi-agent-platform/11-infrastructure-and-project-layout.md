# 11 基础设施与项目结构

| 项目 | 内容 |
| --- | --- |
| 文档状态 | Draft |
| 模块定位 | 定义支撑组件、设备部署角色和代码目录规划 |
| 关联文档 | [00 整体架构](./00-architecture-overview.md)、[09 Artifact Service](./09-artifact-service.md)、[10 安全与审计](./10-security-and-audit.md) |

## 1. 核心数据与中间件

| 组件 | 用途 |
| --- | --- |
| PostgreSQL | Task、Agent、Node、Role 等业务数据 |
| Redis | 缓存、任务协调、临时状态 |
| Celery | 异步任务和定时调度 |
| MinIO | AI 产物、日志附件和文件存储 |
| SSE / WebSocket | 前端实时事件反馈 |
| WireGuard | 云端和内网设备之间的安全网络 |

原则：

- 业务状态以 PostgreSQL 为准，Redis 不承担唯一的任务存储。
- Celery 负责异步与定时触发，长连接执行事件仍通过 Gateway 与执行回传链路处理。
- MinIO 只保存文件正文，元数据和权限关系在数据库。

## 2. 设备部署角色

| 设备 | 部署内容 | 不部署 |
| --- | --- | --- |
| 云服务器 | Django 后端、Task Center、Orchestrator、Agent Gateway、MCP Server、Celery、数据库与对象存储、部分 Worker Runtime | 不直接操作内网设备文件系统 |
| 内网服务器 | Worker Runtime、Hermes、Claude Agent SDK、Local MCP Server、本地执行工具 | 不承载控制平面调度逻辑 |
| 开发笔记本 | 代码开发、调试和测试环境 | 不注册为生产 Node，不接收生产任务 |

新增独立服务主要是 Agent Gateway 的接入能力和 Homeops MCP Server；MinIO 的引入遵循现有产物方案。具体是新增进程还是复用现有 Django 服务，在实施时按部署复杂度决定。

## 3. 目标目录规划

方案层面的目标结构：

```text
homeops/
|
+-- apps/
|   |
|   +-- chat/                 # 现有 ADK 对话
|   +-- nodes/                # Node 设备管理
|   +-- agents/               # Agent Registry
|   +-- roles/                # Role 管理
|   +-- tasks/                # Task Center
|   +-- orchestrator/         # 调度中心
|   +-- gateway/              # Worker 通信网关
|   +-- runtimes/             # Runtime Adapter
|   +-- mcp/                  # MCP Server
|   +-- patrol/               # 定时巡检
|   +-- artifacts/            # 产物管理
|
+-- workers/
|   +-- celery.py
|   +-- tasks.py
|
+-- worker_runtime/
|   +-- client.py
|   +-- heartbeat.py
|   +-- dispatcher.py
|   +-- event_reporter.py
|   +-- runtimes/
|
+-- docs/
    +-- architecture.md
    +-- task-center.md
    +-- agent-runtime.md
    +-- worker-protocol.md
    +-- security.md
```

在现有 Homeops 项目基础上逐步增加模块，不需要一次性重构。

## 4. 与现有仓库结构的对齐（待确认）

当前仓库采用 `backend/` 下的 Django App 与 `frontend/` 前端的结构，且已有 `ai_assistant`、`ai_review` 等业务应用。落地时需要明确：

- 目标结构中的 `apps/` 是逻辑划分，实际代码应放在现有后端布局下，不另建一套并行项目骨架。
- 新模块的 App 粒度：`nodes` / `agents` / `roles` 是否合并为执行资源管理模块，`tasks` 与 `orchestrator` 是否同 App 分层。
- `worker_runtime` 是独立 Python 包，随 Worker 部署到各 Node，不与 Web 进程耦合。
- `chat` 对应现有 ADK 对话能力，不新建重复对话 App。
- `artifacts` 与现有 AI 助手产物方案的复用方式见 [09](./09-artifact-service.md)。
- 文档统一放在 `docs/multi-agent-platform/`，不再按目标结构另建一组顶层文档。

以上属于落地边界决策，定稿后再进入编码，避免先建目录再返工。

## 5. 配置与部署原则

- Node 身份、Gateway 地址、Runtime 配置通过环境变量或配置文件注入，不硬编码。
- 云服务器与内网服务器使用同一套 Worker Runtime 发布物，按 Node 配置区分能力。
- 数据库迁移、MinIO 初始化和凭证下发分步骤执行，不由多个 Worker 并发修改共享配置。
- 监控覆盖 Worker 在线率、任务积压、执行失败率、事件回传延迟和存储容量。
- 备份覆盖 PostgreSQL 业务数据和 MinIO 产物，恢复后校验产物引用与权限。
