# 07 MCP Server

| 项目 | 内容 |
| --- | --- |
| 文档状态 | Draft |
| 模块定位 | 为 Agent 提供统一的 Homeops 业务工具接口和设备本地工具接口 |
| 关联文档 | [03 Task Center](./03-task-center.md)、[06 Worker Runtime](./06-worker-runtime-adapters.md)、[08 Patrol](./08-patrol.md)、[10 安全与审计](./10-security-and-audit.md) |

## 1. 定位与边界

需要明确区分：

- **Orchestrator 负责调度**。
- **MCP Server 负责提供工具**。
- **Task Service 负责业务逻辑**。
- **Worker Runtime 负责实际执行**。

**MCP 不能代替 Orchestrator**：Agent 可以通过 MCP 创建任务、查询状态、提交结果，但不能通过 MCP 自行决定调度策略或绕过任务中心直接驱动其他 Agent。

## 2. 中心化 MCP Server

建议建设独立的 Homeops MCP Server，通过 Streamable HTTP 提供接口。

### 2.1 Task Tools

```text
create_task
get_task
list_tasks
update_task
assign_task
submit_task_result
add_task_comment
create_subtask
```

### 2.2 Agent Tools

```text
list_agents
get_agent_status
get_agent_capabilities
get_available_agents
get_agent_execution
```

### 2.3 Project Tools

```text
list_projects
get_project_info
get_git_status
get_recent_commits
get_ci_status
get_build_logs
```

### 2.4 Monitoring Tools

```text
get_server_metrics
list_docker_containers
get_container_logs
check_service_health
get_disk_usage
```

Monitoring Tools 主要服务 Patrol；涉及具体设备资源的指标由对应 Node 的本地能力提供，避免云端直接侵入内网设备。

## 3. 本地 MCP Server

需要访问设备资源的工具在 Worker Node 上运行 Local MCP Server：

- Filesystem。
- Shell。
- Docker。
- Git。
- 本地测试工具。
- 本地构建工具。

这样云端控制中心不需要直接访问内网设备的文件系统，设备能力也只暴露给本机执行的 Agent。

## 4. MCP 与 Service 层

MCP Server 不重复实现业务逻辑：

```text
Agent
  |
Homeops MCP Server
  |
Task Service / Agent Service / Project Service
  |
Django ORM
  |
PostgreSQL
```

- 参数校验、权限判断、状态机和审计都在 Service 层完成。
- ADK 对话、前端 API 和 MCP Tool 复用同一 Service，避免多套业务逻辑漂移。
- MCP 返回结果保持精简，大文本和文件通过产物引用传递。

## 5. 第一阶段最小工具集合

```text
create_task
get_task
list_tasks
submit_task_result
add_task_comment
list_agents
get_agent_status
```

项目、构建和监控工具随 M2 / M3 逐步开放，不在首版一次性实现全部清单。

## 6. 安全要求

- MCP 调用携带可识别的 Agent / Role 身份，后端按 Role 和 Tool 做真实授权。
- 只读工具与写操作工具分组管理，Patrol 默认只读。
- 高风险工具（部署、删除、推送代码等）需要审批，不能只凭 Agent 自发调用。
- 工具调用纳入审计：调用者、任务、参数摘要、结果和耗时。
- 不在工具响应中返回凭证、完整环境变量或无关敏感配置，详见 [10](./10-security-and-audit.md)。
