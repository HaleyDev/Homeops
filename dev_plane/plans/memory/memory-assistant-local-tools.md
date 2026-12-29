# 开发计划：内置助手共享记忆子 Agent 接入（`shared-memory-mcp` / 子项 5）（已完成归档）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `shared-memory-mcp`（子 Feature：内置助手接入） |
| 所属模块 | 共享记忆（`backend/apps/memory/tools.py`、`backend/apps/memory/agent/`）+ `ai_assistant`（仅 `agent/agent.py`） |
| 状态 / 优先级 | 已完成 / P1（2026-12-29 验收通过并归档） |
| 里程碑 | M4 平台增强：2026-12-27 ~ 2026-12-31 |
| 涉及范围 | 新增 `memory/tools.py`（4 个本地 async 工具）、`memory/agent/`（`create_memory_agent(model)`）；修改 `ai_assistant/agent/agent.py` 挂 `sub_agents` 与 instruction |
| 前置依赖 | MCP 第一阶段 Service 公开入口（`search_memory_documents` / `get_memory_documents` / `create_memory_for_agent` / `update_memory_for_agent`）与自动向量化、权限/编辑锁规则已就绪 |

## 关联设计文档

- 主契约（Implemented）：[共享记忆子 Agent 接入内置助手设计](obsidian://open?vault=notes&file=homeops/shared-memory/memory-assistant-subagent-design)
- 4 工具 Service 契约（Implemented）：[共享记忆 MCP 第一阶段设计](obsidian://open?vault=notes&file=homeops/shared-memory/memory-mcp-phase-1-design)

## 1. 实际落地形态（最小改动、纯 sub agent 挂载）

- **只加子 Agent**：`agent.py` 直接 `sub_agents=[create_skill_hub_agent(model), create_memory_agent(model)]`，转交规则直接写在主 Agent `instruction`；**不改 `chat.py`、不改 `create_agent` 签名、不加 settings 开关**。
- 工具为 `memory/tools.py` 模块级 4 个 `async def`：`search_memory` / `get_memory` / `create_memory` / `update_memory`（与外部 MCP 一致，无删除、`upsert`、`base_version`、`scope`）。
- 当前用户身份由 ADK 框架自动注入的 `tool_context: ToolContext` 提供（模型 JSON Schema 中不含该参数），闭包/同步段按 `tool_context.user_id` 查 `is_active=True` 用户后直调 `services`（`sync_to_async(thread_sensitive=True)`），不走 HTTP MCP、不签发 Api-Key。

## 2. 交付与验收结果（已归档）

- **单测与检查**：`manage.py test apps.memory apps.ai_assistant` → **43 tests OK**；`manage.py check` 0 issues；`makemigrations --check --dry-run` 无变更。`chat.py` 与 `settings.py` `git diff` 为空。
- **ADK schema 校验**：`FunctionTool` 生成的模型参数 schema 不含 `tool_context`/`user_id`，运行时自动注入并正确解析当前用户。
- **真实 SSE 对话验收（`POST /api/ai/chat/`，真实 LLM）**：
  - 主 Agent `transfer_to_agent(agent_name='memory_assistant')` → 子 Agent `search_memory` 命中 ID 19（score≈0.65），排除低分无关文档，准确回答 MinIO 自愈与备份参数风险。
  - 子 Agent 写链路验证通过（查重 → 创建 → 整篇融合更新 v1→v2 → 自动向量化到 `ready`）。临时会话与临时文档均已清理。
