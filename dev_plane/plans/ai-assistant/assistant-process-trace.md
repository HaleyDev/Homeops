# 开发计划：对话过程追踪（assistant-process-trace）

| 项目 | 内容 |
| --- | --- |
| Feature ID | assistant-process-trace |
| 所属模块 | AI 助手（backend/ai_assistant + 前端对话页） |
| 状态 / 优先级 | 进行中 / P1 |
| 里程碑 | M2：2026-10-10 ~ 2026-11-14 |
| 涉及范围 | Agent 过程事件、SSE 事件、对话历史回放、前端过程时间线 |

## 关联设计文档

- 主契约：[AI 助手过程追踪设计](obsidian://open?vault=notes&file=homeops/ai-assistant/ai-assistant-process-trace-design)
- 工具接入：[ADK MCP 集成设计](obsidian://open?vault=notes&file=homeops/ai-assistant/adk-mcp-integration-design)
- 现状对齐：[ADK SSE 对话现状](obsidian://open?vault=notes&file=homeops/ai-assistant/adk-sse-chat-current-state)

## 现在要做什么

让一次对话中的思考、工具调用、工具结果可追踪、可回放，并在前端以过程时间线呈现，而不是只有最终回答。

## 需要做哪些东西

1. **过程事件采集**：按设计落 `thinking` / `tool_call` / `tool_response` 等事件，保证稳定 id 与调用配对；SSE 只追加事件类型，不改变已有事件契约。
2. **历史回放**：助手消息携带过程事件与 `tool_call_id` 关联；刷新或重进会话后可完整还原时间线。
3. **前端过程区**：对话页新增可折叠过程区（默认收起），展示工具名称、状态、耗时与结果摘要；错误工具调用有明确标识。
4. **MCP 工具统一追踪**：MCP 工具调用复用同一 `function_call` / `function_response` 通道，按白名单暴露，不新增并行事件体系。
5. **测试**：事件配对、SSE 顺序、历史回放与 MCP 工具事件的单元/联调用例。

## 交付内容

- 过程事件存储与 SSE 输出、历史回放字段。
- 前端过程时间线组件与对话页接入。
- 过程追踪与回放测试通过。

## 验收标准

- 工具调用从开始到结束可完整配对，刷新后不丢失。
- MCP 与内置工具在同一时间线中展示，无重复事件。
