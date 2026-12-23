# 开发计划：Agent 技能发现（skill-agent）

| 项目 | 内容 |
| --- | --- |
| Feature ID | skill-agent |
| 所属模块 | Skill Hub（Agent 运行时侧） |
| 状态 / 优先级 | 未开始 / P1 |
| 里程碑 | M3：2026-11-15 ~ 2026-12-20 |
| 前置条件 | Skill Hub 上传/发布已完成；技能加载见 [AI 助手技能计划](../ai-assistant/assistant-skills.md) |

## 关联设计文档

- 主契约：[Skill Hub 设计](obsidian://open?vault=notes&file=homeops/skill-hub/skill-hub-design)
- 运行时加载：[ADK Skills 集成设计](obsidian://open?vault=notes&file=homeops/ai-assistant/adk-skills-integration-design)

## 现在要做什么

打通「技能发布 → Agent 可用」的最后一公里：依赖锁定收尾，以及 Agent 侧按锁定版本解析、挂载技能。

## 需要做哪些东西

1. **依赖锁定收尾（进行中）**：完善 `skills-lock.json` 的生成与更新流程，记录技能来源、版本、校验值；发布动作与锁定文件保持一致。
2. **Agent 解析与挂载（未开始）**：Agent 启动或技能更新时读取锁定文件，解析技能目录并挂载到运行时；版本不符或校验失败时拒绝加载并给出错误。
3. **同步机制**：明确发布到 Agent 可见的触发方式（轮询、重启或主动刷新），避免多实例版本漂移。

## 交付内容

- 锁定文件流程与校验逻辑、Agent 侧解析挂载实现。
- 发布新技能后 Agent 可发现并使用、非法版本被拒绝的联调记录。

## 验收标准

- Agent 使用的技能版本与锁定文件严格一致。
- 校验失败不影响 Agent 其他能力。
