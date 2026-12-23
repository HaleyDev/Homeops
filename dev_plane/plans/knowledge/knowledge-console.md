# 开发计划：知识库管理控制台（knowledge-console）

| 项目 | 内容 |
| --- | --- |
| Feature ID | knowledge-console |
| 所属模块 | 知识库（backend/knowledge + 前端知识库页） |
| 状态 / 优先级 | 进行中 / P1 |
| 里程碑 | M2：2026-10-10 ~ 2026-11-14 |
| 涉及范围 | 文档分块、索引运维、检索调试；基础上传/解析/向量化已完成 |

## 关联设计文档

- 总体：[知识库设计](obsidian://open?vault=notes&file=homeops/knowledge-base/knowledge-base-design)
- 已交付基础：[Phase 1](obsidian://open?vault=notes&file=homeops/knowledge-base/knowledge-base-phase-1)、[Phase 2](obsidian://open?vault=notes&file=homeops/knowledge-base/knowledge-base-phase-2)
- 前端约定：[前端命名规范](obsidian://open?vault=notes&file=homeops/engineering-guides/frontend-naming-convention)

## 现在要做什么

补齐知识库的运维与调试能力：文档分块可视化预览、索引重建操作、检索效果在线调试。

## 需要做哪些东西

1. **分块预览（进行中）**：文档分块列表接口（分页、序号、字符数），前端抽屉或详情页展示 chunk 内容。
2. **重建索引（进行中）**：对既有文档触发重新解析/向量化，复用现有 Celery 任务与版本号递增（`vector_version + 1`），前端展示任务状态。
3. **检索调试（未开始）**：在线查询表单（query、top_k、知识库范围），返回命中 chunk、相似度评分与引用来源，便于评估解析与向量参数。

## 交付内容

- 分块预览与重建索引的接口 + 页面操作闭环。
- 检索调试面板与结果展示。
- 接口与前端交互测试。

## 验收标准

- 重建索引不产生重复向量数据，任务状态可见。
- 检索结果可定位到具体文档与分块。
