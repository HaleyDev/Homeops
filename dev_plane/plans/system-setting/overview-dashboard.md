# 开发计划：概览统计接口与首页工作台精简（setting-overview-dashboard）

| 项目 | 内容 |
| --- | --- |
| Feature ID | setting-overview-dashboard |
| 所属模块 | 系统设置（`system_setting`）+ 前端概览/首页 |
| 状态 / 优先级 | 已完成（done） / P1 |
| 里程碑 | M4 平台增强：2027-01-02 ~ 2027-01-03 |
| 涉及范围 | `system_setting` 只读统计接口、`skill_hub`/`ai_review`/`knowledge`/`memory` 公开只读统计 service、前端 `/home` 工作台与 `/dashboard/analytics` 分析页 |
| 前置依赖 | 无新增模型、无新依赖、无数据库迁移 |

## 关联设计文档

- 目标 Obsidian 契约位置：[概览统计与工作台设计](obsidian://open?vault=notes&file=homeops/system-setting/overview-dashboard-design)（当前执行环境未挂载 Obsidian MCP，且配置的 vault 本机路径不存在；接口契约以本计划与用户已确认结论为准，环境可访问 vault 后补登该文档）。
- 用户确认结论：
  - 概览统计 HTTP 接口统一放在 `system_setting` App 下；
  - 概览统计接口全部只要登录即可访问（`IsAuthenticated`），不区分超管与普通用户；原 `/api/mcp-gateway/domains/` 权限不变；
  - 原「概览 → 工作台」合并精简到「首页」`/home`，只放 GitLab、Harbor、Headlamp 三个应用，UI 参考经典工作台问候横幅 + 分栏应用卡片，该部分纯前端改动。
  - 概览统计覆盖 5 个业务域：Skill、MCP、Code Review、知识库、共享记忆；**明确不统计 AI 对话（会话/消息）数据**。

## 1. 现在要做什么

- 新增 5 个只读统计接口（统一 `IsAuthenticated`）：
  - `GET /api/system-setting/overview/skills/`：自定义、内置、总 Skill 数与已发布自定义数；
  - `GET /api/system-setting/overview/mcp/`：MCP 服务（域）数、工具方法总数、各域工具数；
  - `GET /api/system-setting/overview/code-review/?days=14`：累计与近 7 天评审数、五状态分布、成功率、连续 N 天趋势（`days` 仅允许 7/14/30，默认 14，按 `Asia/Shanghai` 自然日切分）；
  - `GET /api/system-setting/overview/knowledge/`：知识库数 `knowledge_base_count`、文档总数 `document_count`、分块数 `chunk_count`、文档状态分布 `status_counts`（`uploaded/processing/ready/failed/deleting`，图表文案用「处理完成/处理中」等处理状态表述，不单列「已向量化」统计）；
  - `GET /api/system-setting/overview/memory/`：有效记忆文档数 `document_count`（仅 `status='active'`）、记忆分块数 `chunk_count`（按文档 `chunk_count` 求和）、近 7 天更新文档数 `last_7d_updated_count`、来源平台分布 `platform_counts`（`[{platform, count}]` 按数量降序，空 `platform` 前端显示为「通用」，替代无意义的向量化状态分布）。
- 跨 App 只读统计走对方公开 `services` 入口：`skill_hub`、`ai_review`、`knowledge`、`memory` 各暴露一个只读汇总函数（`get_*_stats_summary`），`mcp_gateway` 复用现有 `list_registered_mcp_apps()`；`system_setting/services/overview.py` 统一函数内延迟导入避免跨域循环依赖。
- 首页 `/home` 改为问候横幅（去掉假天气和右侧假统计）+ 三个应用分栏卡片；移除「概览 → 工作台」菜单，`/dashboard/workspace` 隐藏重定向到 `/home`，`Dashboard` 父路由重定向到分析页。
- `/dashboard/analytics` 接入真实数据，替换指标卡、趋势图与分布图，支持 7/14/30 天切换、刷新、局部加载/失败/空态与中英文案。

## 2. 明确不做什么

- 不新建表、不写迁移、不加缓存或新第三方依赖。
- 不放宽 `/api/mcp-gateway/domains/`、`/api/system-setting/llm/*` 的既有权限。
- 不统计 AI 助手会话与消息数据（用户明确要求排除）。
- 不改造首页以外顶栏通知弹窗中的其他演示数据，不改「概览 → 分析页」以外的知识库/LLM 配置页面。

## 3. 交付内容与验收标准

- 后端：上述 5 个接口返回 `{code: 0, data, message}`，匿名访问返回 401/403，非法 `days` 返回 400，普通登录用户 5 个接口均返回 200；相关 App 单元测试与 `manage.py check` 通过。
- 前端：`/home` 仅展示真实问候与三个内嵌图标应用（点击新窗口打开，离线可用），`/dashboard/analytics` 不再含硬编码趋势/占比数据；Vitest、`pnpm -F @vben/web typecheck` 与生产构建通过。
- 完成后将 `features.json` 与本计划状态更新为 `done`，并从 `plans/README.md` 待办表移除。

## 4. 完成要点与归档说明（2027-01-02）

- 后端：`skill_hub`、`ai_review`、`knowledge`（`get_knowledge_stats_summary`）、`memory`（`get_memory_stats_summary`）公开只读统计 service 与 `system_setting.services.overview` 编排（函数内延迟导入规避循环依赖）已落地；`GET /api/system-setting/overview/{skills,mcp,code-review,knowledge,memory}/` 统一 `IsAuthenticated` 且返回 `{code: 0, data, message}`。按用户要求已彻底移除 AI 对话统计的接口、service 与测试。
- 首页与工作台：`/home` 已改为 `WorkbenchHeader` 动态问候（覆盖默认假统计插槽）+ GitLab/Harbor/Headlamp 三服务卡片；删除原工作台页面，`/dashboard` 重定向至 `/dashboard/analytics`，`/dashboard/workspace` 隐藏重定向至 `/home`。
- 分析页：6 张指标卡（Skill 总数、MCP 服务数、知识库数、共享记忆文档数、评审累计、评审成功率）+ Code Review 趋势（7/14/30 天切换）+ 5 张分布图（评审状态、知识文档状态、记忆来源平台分布、Skill 构成、各 MCP 工具数）均接真实数据；公共逻辑抽取为 `useOverviewResource`、`MetricCard`、`DistributionCard`；局部失败独立重试、旧请求竞态丢弃、空数据态与中英文案齐备，旧 mock 组件与 AI 对话图表已删除。
- 验收结果：后端 `manage.py check`、`makemigrations --check --dry-run` 无变更，`apps.system_setting`/`apps.skill_hub`/`apps.ai_review`/`apps.knowledge`/`apps.memory` 共 198 个测试通过；前端 `web/` 全部 23 个测试文件 116 个 Vitest 测试、`pnpm -F @vben/web typecheck`、生产构建通过。
- 遗留同步项：Obsidian 目标文档 `homeops/system-setting/overview-dashboard-design.md` 因当前环境未挂载 Obsidian MCP 且配置的 vault 路径不存在而暂未写入，后续具备 vault 访问条件时按本契约补登并将状态标为 `Implemented`。
