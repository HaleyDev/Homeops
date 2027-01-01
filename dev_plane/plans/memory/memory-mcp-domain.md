# 开发计划：memory MCP 子应用与网关挂载（`shared-memory-mcp` / 子项 4）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `shared-memory-mcp`（子 Feature：MCP 域接入） |
| 所属模块 | 共享记忆（`backend/apps/memory/mcp/`），复用现有 `homeops-mcp` 容器与 `mcp_asgi.py` |
| 状态 / 优先级 | 已完成 / P1（2026-12-29 第一阶段 4 个外部工具已实现并通过验收，详见 [memory-mcp-tools-phase-1.md](memory-mcp-tools-phase-1.md)；后续 `delete_memory` 工具另列待办） |
| 里程碑 | M4 平台增强：2026-12-27 ~ 2026-12-31 |
| 涉及范围 | 新建 `memory/mcp/__init__.py`、`memory/mcp/server.py`；联调现有 `GET /api/mcp-gateway/domains/` 与前端 `agent-center/mcp` 页；必要时 dev 重启 `homeops-mcp`（不触发 `migrate`） |
| 前置依赖 | 子项 2 Service 公开入口（子项 3 向量化由 Service `on_commit` 触发） |

## 关联设计文档

- [数据模型与接口设计 第 4 节](obsidian://open?vault=notes&file=homeops/shared-memory/HomeOps%20%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%20-%20%E6%95%B0%E6%8D%AE%E6%A8%A1%E5%9E%8B%E4%B8%8E%E6%8E%A5%E5%8F%A3%E8%AE%BE%E8%AE%A1)（3 个工具契约；白名单说明按当前代码「注册即开放」修正）
- 代码参考：`backend/apps/knowledge/mcp/__init__.py`、`backend/apps/knowledge/mcp/server.py`、`backend/utils/mcp/`、`backend/mcp_asgi.py`

## 现在要做什么

按现有 `knowledge` / `demo_app` 的模式实现 `memory` 域独立 `MCPServer` 子应用，声明 `MCPDomainDescriptor` 并自注册到 `utils.mcp`，由现有 `autodiscover_mcp_domains()` 和 `mcp_asgi.py` 自动挂载到 `/mcp/memory`。

明确不做：不改 `backend/mcp_asgi.py`、`utils/mcp/`、`docker-compose*.yml`、`requirements.txt`；不新建 `memory-mcp` 容器；不接 `MCPDomainExposure` 白名单过滤或恢复已删除的 `PATCH /exposure/` 接口（当前代码测试明确断言其 404）；不做 `test-connection` 或外部 MCP 表单。

## 需要做哪些东西

1. **`memory/mcp/server.py`**（参照 `knowledge/mcp/server.py`）：
   - `mcp_server = MCPServer(name='memory', description='HomeOps shared memory tools', log_level='WARNING')`（`from mcp.server.mcpserver import MCPServer`，当前环境 `mcp==2.4.1`）。
   - 3 个模块级函数，类型注解完整、`docstring` 首行为英文摘要、写清 Args/返回值（MCP SDK 据此生成工具 schema）：
     - `search_memory(query: str, top_k: int = <默认 10>, tags: list[str] | None = None, platform: str | None = None, scope: str | None = None) -> dict[str, Any]`（`top_k` 默认值与 settings 默认对齐）
     - `get_memory(ids: list[int]) -> dict[str, Any]`
     - `upsert_memory(content: str, title: str | None = None, id: int | None = None, base_version: int | None = None, tags: list[str] | None = None, platform: str | None = None, scope: str | None = None) -> dict[str, Any]`
   - 薄壳只从 `utils.mcp.get_current_mcp_context()` 取上下文；缺失或 `ctx.user` 无效时返回英文 `status='error'`（如 `'Authenticated MCP user context is missing or inactive.'`）；否则直接进程内调用 `apps.memory.services` 对应函数（传 `user=ctx.user`），**不经 HTTP 自调、不在薄壳写业务逻辑**。工具签名里绝不暴露 `user` / `user_id` 参数。
   - `mcp_server.tool(name=_fn.__name__)(_fn)` 注册；`TOOL_SPECS` 用同一 `_TOOL_FUNCS` 生成 `MCPToolDescriptor`（`search_memory`、`get_memory` 的 `read_only=True`，`upsert_memory` 的 `read_only=False`），避免手写两份清单漂移。
   - `create_streamable_app()` 返回 `mcp_server.streamable_http_app(streamable_http_path='/', stateless_http=True, json_response=True, transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))`（参数与 `knowledge` 一致）。
2. **`memory/mcp/__init__.py`**：调用 `register_mcp_domain(MCPDomainDescriptor(domain_key='memory', display_name='共享记忆', description='...', tools=TOOL_SPECS, app_factory=create_streamable_app))`。现有 `utils.mcp.registry.autodiscover_mcp_domains()` 会自动导入 `apps.memory.mcp` 并注册，`mcp_asgi.py` 自动挂到 `/mcp/memory`，`/api/mcp-gateway/domains/` 与前端 MCP Hub 页自动出现该域。
3. **联调验证**：
   - 容器内 `python manage.py check` 确认注册表包含 `memory` 且不与其他域冲突（`register_mcp_domain` 幂等判断）。
   - 运行本域 ASGI 传输测试（见子项 6）验证 `/mcp/memory` 无尾斜杠直达（不 307）、Api-Key 401、initialize / `tools/list` / `tools/call` 正常。
   - 开发环境 `homeops-mcp` 容器当前已运行但进程不会热加载新模块；代码合入后执行 `docker compose -f docker-compose.dev.yml restart homeops-mcp`（该服务 command 是纯 `uvicorn mcp_asgi:app`，无 `migrate`），再用真实 Api-Key 冒烟一次 `tools/list`。未经用户明确要求不重启生产服务。

## 交付内容与验收标准

- `memory` 域出现在 `GET /api/mcp-gateway/domains/` 响应中（`url_path='/mcp/memory'`、3 个 `tools`），前端 MCP Hub 详情弹窗与客户端配置 JSON 生成可正常展示。
- `/mcp/memory` 外部请求仅接受 `Authorization: Api-Key`；工具调用落库 `owner_user` 为 Key 所属用户。
