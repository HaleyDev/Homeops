# 02 Role 体系

| 项目 | 内容 |
| --- | --- |
| 文档状态 | Draft |
| 模块定位 | 定义业务职责，把「要做什么工作」与「由哪个 Agent 实例执行」解耦 |
| 关联文档 | [00 整体架构](./00-architecture-overview.md)、[01 Agent Registry](./01-node-and-agent-registry.md)、[03 Task Center](./03-task-center.md)、[10 安全与审计](./10-security-and-audit.md) |

## 1. Role 与 Agent 的区别

| 维度 | Role | Agent |
| --- | --- | --- |
| 含义 | 业务职责定义 | 具体执行实例 |
| 内容 | System Prompt、所需能力、可用工具、权限与执行策略 | Runtime 类型、运行环境、实际工具、并发能力 |
| 生命周期 | 相对稳定，由人维护 | 随 Node 和进程上下线变化 |
| 调度作用 | Task 指定目标 Role | Orchestrator 从绑定 Agent 中选择实例 |

Role 不是某个 Agent 的别名，也不是自动生成的 Prompt 模板集合。

## 2. 第一阶段角色规划

| Role | 职责 | 推荐执行者 |
| --- | --- | --- |
| Architect | 需求分析、架构设计、任务拆解 | Claude Agent SDK / ADK |
| Builder | 代码开发、修复、构建和测试 | Hermes / Claude Agent SDK |
| Reviewer | 代码审核、测试结果检查 | Claude Agent SDK |
| Patrol | 服务器、项目、CI 定时巡检 | Claude Agent SDK / ADK |

## 3. Role 配置

每个 Role 具备独立配置：

```json
{
  "role_id": "builder",
  "name": "Builder",
  "description": "负责代码开发、问题修复和测试",
  "system_prompt": "...",
  "required_capabilities": [
    "code_edit",
    "unit_test"
  ],
  "allowed_tools": [
    "git",
    "filesystem",
    "test_runner"
  ],
  "permission_policy": {},
  "timeout": 1800,
  "retry_policy": {
    "max_retries": 2
  }
}
```

| 配置项 | 作用 |
| --- | --- |
| `system_prompt` | 定义该职责的行为边界和输出要求 |
| `required_capabilities` | 与 Agent `capabilities` 匹配，筛选执行资源 |
| `allowed_tools` | 该 Role 可调用的工具白名单，含本地 MCP 工具和中心化业务工具 |
| `permission_policy` | 项目、仓库、目录、环境等权限约束 |
| `timeout` | 单次 Execution 的执行超时 |
| `retry_policy` | 失败重试次数与重试策略，配合 [04 Orchestrator](./04-orchestrator.md) |

## 4. Role 与 Agent 的绑定关系

需要支持：

- 一个 Role 绑定多个 Agent。
- 一个 Agent 承担多个 Role。
- 根据 Agent 状态动态选择执行实例。
- 根据任务需求切换 Agent。
- 配置 Role 的工具权限和执行策略。

```text
Role: Builder
   |
   +-- Hermes-01      (Hermes, Node: internal)
   +-- Claude-02      (Claude Agent SDK, Node: cloud)

Agent: Claude-01
   |
   +-- Role: Architect
   +-- Role: Reviewer
```

绑定关系的要点：

- 绑定是静态配置，调度是动态选择；Agent 下线不影响 Role 定义。
- 同一 Role 下多个 Agent 之间不做能力之外的隐式假设，任务切换 Agent 时必须能通过 Task 上下文继续工作。
- Role 切换执行 Agent 属于新的 Execution，不能覆盖旧执行记录。

## 5. Role 在任务流转中的作用

1. 创建 Task 时指定目标 `role_id`，或由 Architect 拆解子任务时指定。
2. Orchestrator 按 Role 找到候选 Agent，并结合能力、状态、权限和负载进行选择。
3. Worker Runtime 使用该 Role 的 `system_prompt`、工具白名单和超时配置构造本次执行。
4. Role 的 `permission_policy` 在后端工具调用时真正生效，不只写进 Prompt。
5. Reviewer 角色的审核结论驱动 Task 进入 Completed 或退回 Builder，见 [03](./03-task-center.md)。

## 6. Skills 与既有能力的复用

- Homeops 已有 Skills 扩展机制，Role 的能力描述应尽量复用现有 Skills 与工具定义，避免为 Role 另建一套平行的 Prompt / Skill 体系。
- ADK 对话入口仍然是独立业务 Agent，不因为引入 Role 就重写现有对话链路。

## 7. 第一阶段不做

- 不自动创建或修改 Role。
- 不让 Agent 自行扩大 `allowed_tools` 或 `permission_policy`。
- 不做 Role 的自动路由学习和动态成本优化。
- 不引入可视化工作流编辑器来表达 Role 之间的流转。
