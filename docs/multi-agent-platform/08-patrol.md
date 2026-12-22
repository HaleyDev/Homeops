# 08 Patrol 定时巡检

| 项目 | 内容 |
| --- | --- |
| 文档状态 | Draft |
| 模块定位 | 主动发现系统和项目异常，并在需要时自动创建任务 |
| 关联文档 | [03 Task Center](./03-task-center.md)、[07 MCP Server](./07-mcp-server.md)、[04 Orchestrator](./04-orchestrator.md)、[10 安全与审计](./10-security-and-audit.md) |

## 1. 定位

Patrol 是系统中的主动发现 Role，不只执行人工创建的任务，还定期检查系统和项目状态。

关键原则：

- 巡检记录与工单分离，正常巡检不创建 Task。
- 异常提单必须去重，避免每次巡检生成重复工单。
- Patrol 初期只读，修复由 Builder 执行。

## 2. 巡检类型

| 巡检类型 | 检查内容 | 频率 |
| --- | --- | --- |
| Docker 巡检 | 容器状态、异常退出 | 每 10 分钟 |
| 服务器巡检 | CPU、内存、磁盘 | 每小时 |
| CI 巡检 | 构建失败、流水线异常 | 事件触发 |
| 项目健康检查 | 服务状态、关键接口 | 每天 |
| 依赖安全检查 | 依赖漏洞和版本问题 | 每周 |

具体频率根据实际使用情况调整，配置化管理，不写死在 Agent Prompt 中。

## 3. 巡检执行流程

```text
Celery Beat
     |
Scheduler
     |
Create Inspection Job
     |
Patrol Agent
     |
Monitoring Tools
     |
Analyze Results
     |
   +------+------+
   |             |
 Normal        Abnormal
   |             |
Record       Create Task
                 |
             Task Center
                 |
             Orchestrator
                 |
              Builder
```

- Celery Beat 只负责触发，巡检执行进入平台任务与执行体系，保留 Inspection 记录。
- Patrol 通过 Monitoring Tools 获取指标，而不是由控制平面直接登录设备执行命令。
- 异常判定和提单都留下可审计的依据（指标、日志摘要、时间）。

## 4. Inspection Record 与 Task 分离

| 模型 | 记录内容 |
| --- | --- |
| Inspection Record | 每次巡检的对象、时间、检查项、结果、正常或异常、异常指纹 |
| Task | 只有需要后续处理的异常才创建，进入统一任务流转 |

正常巡检只沉淀记录和趋势，不污染任务列表。

## 5. 异常去重

建议使用异常指纹：

```text
node_id + service_name + error_type + resource_id
```

处理规则：

- 首次发现异常：创建 Task，并记录异常指纹。
- 异常持续存在：更新已有工单的最近发现时间、次数和最新证据，不重复创建。
- 异常恢复：记录恢复事件，可按规则关闭或进入人工确认。
- 异常再次出现且原工单已关闭：按策略重新打开或新建，保留历史关联。

指纹字段需要保持稳定，避免把每次变化的时间戳、随机值纳入指纹导致去重失效。

## 6. 权限与修复边界

- Patrol 初期优先只读权限：查询指标、日志、状态，不执行修复。
- 修复操作由 Builder 执行，并根据风险等级决定是否需要人工审批。
- 删除容器、修改配置、重启关键服务等高风险动作遵循 [10](./10-security-and-audit.md) 的审批要求。
- 自动提单不等于自动修复，是否自动派发给 Builder 可按异常类型和风险配置。

## 7. 第一阶段范围

Patrol 完整能力属于 M3：

- M1 / M2 可以先复用巡检工具做只读查询，不启用自动修复。
- M3 实现 Celery Beat 定时巡检、异常指纹去重、自动提单和恢复跟踪。
- 不在首版实现复杂的根因分析和自动容量调整。
