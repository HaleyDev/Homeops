# HomeOps 开发计划（dev_plane）

| 项目 | 内容 |
| --- | --- |
| 项目名 | HomeOps |
| 文档类型 | 可执行开发计划 |
| 维护约定 | 一个「模块 / 大 Feature」一个文件夹；一个「子 Feature」一份文档；只维护当前待办，历史已交付能力以代码和 Obsidian 设计稿（vault `notes` 的 `homeops/` 目录）为准 |

## 目录结构

```text
dev_plane/
├── overview/                 # 总预览（全局 Feature 台账，原 features.json / index.html）
│   ├── features.json         # 全部 Feature 的 id / 状态 / 优先级 / 里程碑（唯一事实来源）
│   └── index.html            # 总预览页面
└── plans/                    # 开发计划（本目录）
    └── <模块>/<feature>.md   # 每个子 Feature 一份计划
```

## 编写约定

每份计划文档回答四件事：

1. **现在要做什么**：当前要落地的范围，以及明确不做什么。
2. **需要做哪些东西**：接口、表、服务、前端页面、配置等具体拆解。
3. **交付内容**：可验收的交付物与验收标准。
4. **关联文档**：通过 Obsidian 链接（`obsidian://open?vault=notes&file=...`）引用 Obsidian vault `notes` 中 `homeops/` 目录下的方案设计，设计契约以 Obsidian 文档为准，计划只负责拆解执行。

状态与优先级与 [overview/features.json](../overview/features.json) 保持一致；Feature 完成后，在本文档标注完成并归档要点，不重复抄写设计全文。

## 当前待办索引

仅覆盖未完成（in_progress / todo）的 Feature。已完成的登录、知识库基础链路、GitLab Client 等不再补计划。

| 模块 | Feature | 状态 | 优先级 | 里程碑 |
| --- | --- | --- | --- | --- |
| AI Review（当前重点） | [MR 自动代码评审（CI 触发）](ai-review/review-webhook.md) | 进行中 | P0 | M3（11-15 ~ 12-20） |
| AI Review | [AI 生成单元测试](ai-review/review-unit-test.md) | 未开始 | P1 | M3（11-15 ~ 12-20） |
| 权限 | [账号权限体系与菜单权限](accounts/accounts-rbac.md) | 进行中 | P0 | M2（10-10 ~ 11-14） |
| 账户与认证 | [API Key 依赖与模型迁移](accounts/api-key-model-setup.md)（accounts-api-key 子项 1） | 未开始 | P1 | M4（2026-12-22 ~ 2027-01-05） |
| 账户与认证 | [明文加密与签发/解密服务](accounts/api-key-crypto-service.md)（accounts-api-key 子项 2） | 未开始 | P1 | M4（2026-12-22 ~ 2027-01-05） |
| 账户与认证 | [API Key 认证类](accounts/api-key-auth-class.md)（accounts-api-key 子项 3） | 未开始 | P1 | M4（2026-12-22 ~ 2027-01-05） |
| 账户与认证 | [Key 管理接口与路由](accounts/api-key-management-api.md)（accounts-api-key 子项 4） | 未开始 | P1 | M4（2026-12-22 ~ 2027-01-05） |
| 账户与认证 | [测试回归与文档收尾](accounts/api-key-tests-docs.md)（accounts-api-key 子项 5） | 未开始 | P1 | M4（2026-12-22 ~ 2027-01-05） |
| AI 助手 | [对话过程追踪](ai-assistant/assistant-process-trace.md) | 进行中 | P1 | M2（10-10 ~ 11-14） |
| AI 助手 | [技能加载与使用](ai-assistant/assistant-skills.md) | 未开始 | P1 | M3（11-15 ~ 12-20） |
| 知识库 | [知识库管理控制台](knowledge/knowledge-console.md) | 进行中 | P1 | M2（10-10 ~ 11-14） |
| Skill Hub | [Agent 技能发现](skill-hub/skill-agent.md) | 未开始 | P1 | M3（11-15 ~ 12-20） |
| 系统设置 | [审计日志](system-setting/setting-audit.md) | 未开始 | P2 | M4（12-21 ~ 01-31） |
| 日志中心 | [日志检索与采集](logcenter/log-collect.md) | 未开始 | P1 | M4（12-21 ~ 01-31） |
| 基础设施 | [CI/CD 流水线](infra/infra-cicd.md) | 进行中 | P1 | M1（09-01 ~ 10-09） |
| 共享记忆 | [共享记忆 Web 管理与手动向量化](memory/memory-web-management.md)（Feature `memory-web-management`） | 进行中 | P1 | M4（2026-12-29 ~ 2026-12-31） |
| 共享记忆 | [共享记忆服务（MCP + 本地工具）总览](memory/shared-memory-mcp.md)（父 Feature `shared-memory-mcp`） | 未开始 | P1 | M4（2026-12-27 ~ 2026-12-31） |
| 共享记忆 | [App 骨架与双表模型迁移](memory/memory-model-setup.md)（shared-memory-mcp 子项 1） | 已完成 | P1 | M4（2026-12-27 ~ 2026-12-31） |
| 共享记忆 | [共享记忆核心 Service](memory/memory-core-services.md)（shared-memory-mcp 子项 2） | 未开始 | P1 | M4（2026-12-27 ~ 2026-12-31） |
| 共享记忆 | [Celery 异步向量化与分块原子替换](memory/memory-vectorization-task.md)（shared-memory-mcp 子项 3） | 未开始 | P1 | M4（2026-12-27 ~ 2026-12-31） |
| 共享记忆 | [memory MCP 子应用与网关挂载](memory/memory-mcp-domain.md)（shared-memory-mcp 子项 4） | 未开始 | P1 | M4（2026-12-27 ~ 2026-12-31） |
| 共享记忆 | [内置助手本地方法工具接入](memory/memory-assistant-local-tools.md)（shared-memory-mcp 子项 5） | 未开始 | P1 | M4（2026-12-27 ~ 2026-12-31） |
| 共享记忆 | [端到端测试、文档同步与验收](memory/memory-tests-acceptance.md)（shared-memory-mcp 子项 6） | 未开始 | P1 | M4（2026-12-27 ~ 2026-12-31） |

## 总预览

```bash
cd dev_plane/overview
python3 -m http.server 8899
# 浏览器打开 http://localhost:8899/
```
