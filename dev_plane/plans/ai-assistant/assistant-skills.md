# 开发计划：技能加载与使用（assistant-skills）

| 项目 | 内容 |
| --- | --- |
| Feature ID | assistant-skills |
| 所属模块 | AI 助手（与 Skill Hub 联动） |
| 状态 / 优先级 | 未开始 / P1 |
| 里程碑 | M3：2026-11-15 ~ 2026-12-20 |
| 前置条件 | 对话链路与过程追踪可用；Skill Hub 已具备技能上传与发布 |

## 关联设计文档

- 主契约：[ADK Skills 集成设计](obsidian://open?vault=notes&file=homeops/ai-assistant/adk-skills-integration-design)
- 技能来源：[Skill Hub 设计](obsidian://open?vault=notes&file=homeops/skill-hub/skill-hub-design)
- Agent 侧联动计划：[Agent 技能发现](../skill-hub/skill-agent.md)

## 现在要做什么

让 Agent 能加载并使用经过校验的 Skill：内置只读 Skill 目录先行，后续与 Skill Hub 发布版本联动。

## 需要做哪些东西

1. **内置 Skill 目录**：只读目录与模板规范，含 frontmatter 校验规则。
2. **加载机制**：`SkillToolset` 接入 Agent 运行时，明确加载时机与失败降级。
3. **校验与测试**：格式校验、加载失败提示、技能指令注入的回归用例。
4. **Skill Hub 联动**：已发布版本同步到 Agent 可用目录，版本与 `skills-lock.json` 对齐。

## 交付内容

- 内置 Skill 目录与示例技能、加载与校验实现。
- 至少一个技能在对话中可被 Agent 正确使用的联调记录。

## 验收标准

- 非法 Skill 不会导致对话主流程崩溃。
- 技能版本可追踪，与 Skill Hub 发布记录一致。
