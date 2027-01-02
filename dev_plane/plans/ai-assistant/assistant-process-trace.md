# 开发计划：对话过程追踪（assistant-process-trace）

| 项目 | 内容 |
| --- | --- |
| Feature ID | assistant-process-trace |
| 所属模块 | AI 助手（backend/ai_assistant + 前端对话页） |
| 状态 / 优先级 | 已完成 / P1（2027-01-02 对照代码核对归档） |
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

## 完成要点与归档说明（2027-01-02 核对）

对照当前代码，上述拆解已全部落地，`features.json` 本 Feature 及 3 个子项已改为 `done`，并从 `plans/README.md` 待办表移除：

- **事件采集与持久化**：`ai_assistant/streaming.py` 统一处理 ADK `part.thought` 与 `function_call` / `function_response`，输出 `thinking`、`tool_call`、`tool_response` SSE 事件并按稳定 `id` 配对状态（`running` → `completed`/`error`），落库到 `Message.thinking` 与 `Message.tool_calls`；`ai_assistant/tests.py` 有事件聚合与 SSE 用例。
- **历史回放**：会话消息 Serializer 返回 `thinking`、`tool_calls`；前端 `views/ai-assistant/message-utils.ts` 从历史字段恢复过程数据，并合并流式增量事件（测试见 `__tests__/message-utils.test.ts`、`chat-stream.test.ts`）。
- **前端过程区**：`views/ai-assistant/components/agent-process-details.vue` 提供可折叠「思考与执行过程」面板（由 `processExpanded` 控制），展示思考内容、工具名称、状态标签、原始工具名与结果摘要，错误调用有明确标识。
- **MCP 工具统一追踪的实际形态**：内部 MCP 域工具通过 `services/chat.py` 的 `_build_local_mcp_tools`（`mcp_gateway` / `demo` / `knowledge` 本地工具包装）注入 ADK，同样走 `function_call` / `function_response` 通道被 `streaming.py` 采集，未新增并行事件体系；未接入远端 HTTP `McpToolset` 自连（与「本地工具直调 Service」的整体方向一致）。
