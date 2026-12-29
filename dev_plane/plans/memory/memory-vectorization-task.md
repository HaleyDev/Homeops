# 开发计划：Celery 异步向量化与分块原子替换（`shared-memory-mcp` / 子项 3）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `shared-memory-mcp`（子 Feature：异步向量化） |
| 所属模块 | 共享记忆（`apps/memory/services/vectorization.py`、`tasks.py`、`services/__init__.py`） |
| 状态 / 优先级 | 已完成 / P1（`services/vectorization.py` 与 `tasks.py` 已落地到 `knowledge` 队列，并在 MCP 第一阶段自动投递链路中回归验证） |
| 里程碑 | M4 平台增强：2026-12-27 ~ 2026-12-31 |
| 涉及范围 | 向量化认领/切分/Embedding/事务替换/失败标记、Celery 任务薄壳与投递失败补偿 |
| 前置依赖 | 子项 1（模型、`knowledge` 队列路由、`MEMORY_*` 配置）与子项 2 的投递约定 |

## 关联设计文档

- [数据模型与接口设计 3.3 节](obsidian://open?vault=notes&file=homeops/shared-memory/HomeOps%20%E5%85%B1%E4%BA%AB%E8%AE%B0%E5%BF%86%20-%20%E6%95%B0%E6%8D%AE%E6%A8%A1%E5%9E%8B%E4%B8%8E%E6%8E%A5%E5%8F%A3%E8%AE%BE%E8%AE%A1)（幂等切换算法）
- 代码参考：`backend/apps/knowledge/tasks.py`、`backend/apps/knowledge/services/vectorization.py`（结构参考，**错误文案必须改英文**）

## 现在要做什么

实现任务名固定为 `memory.document.vectorize` 的异步向量化流水线：在锁外计算分块向量，在短事务内原子替换旧分块并推进 `active_version`，保证旧版本检索零空窗、乱序任务不覆盖新版本、失败不破坏线上分块。

明确不做：不在任务里持有 Redis 写锁或长 DB 事务做 Embedding；不从文件/MinIO 读正文（直接读 `doc.content`）；不透传 `knowledge` 中文 `safe_message` / 中文分块异常文案到库或返回值；不新增 Celery Worker 队列。

## 需要做哪些东西

1. **投递函数 `dispatch_memory_vectorize(document_id, target_version)`**：
   - 参考 `knowledge.tasks.dispatch_vectorization`，用 `apply_async(kwargs={'document_id': ..., 'target_version': ...}, task_id=f'memory.document.vectorize:{document_id}:{target_version}', queue='knowledge')` 投递。
   - 捕获异常时，仅将 `pk=document_id, version=target_version, vectorization_status='processing'` 的记录 `.update(vectorization_status='failed', error_message=<英文固定投递失败文案>)`（条件更新避免覆盖更新版本状态），记英文 ERROR 日志（只带 id/version/error type），返回 `False`；成功返回 `True`。
2. **Celery 薄壳 `tasks.py`**：
   - `@shared_task(bind=True, name='memory.document.vectorize', acks_late=True, reject_on_worker_lost=True, soft_time_limit=settings.KNOWLEDGE_TASK_SOFT_TIME_LIMIT, time_limit=settings.KNOWLEDGE_TASK_TIME_LIMIT)`；
   - 只解析 `document_id`、`target_version` 并调用 `services/vectorization.py` 的处理函数（不在 task 里堆业务逻辑）。
3. **处理函数 `process_memory_vectorization(document_id, target_version, *, embedder_factory=OpenAICompatibleEmbedder)`**：
   - **原子认领**：`MemoryDocument.objects.filter(pk=document_id, version=target_version, vectorization_status='processing').update(updated_at=timezone.now())`（或加任务认领 token/时间戳字段需先同步模型设计；首选不扩字段、用条件 update 校验版本与 processing 状态），影响行数为 0 直接返回 `False` 不做功。
   - **锁外分块与 Embedding**：读取 `doc.content`，调 `apps.knowledge.chunking.split_text(doc.content, chunk_size=settings.MEMORY_CHUNK_SIZE, overlap=settings.MEMORY_CHUNK_OVERLAP, max_chunks=settings.MEMORY_MAX_CHUNKS_PER_DOCUMENT)`；空结果按英文失败处理；`source_meta` 取 `chunk.source_meta`（`{'char_start', 'char_end'}`）。
   - `get_effective_model_config(ModelType.EMBEDDING)` + `with embedder_factory(config) as embedder:` 按 `settings.KNOWLEDGE_EMBEDDING_BATCH_SIZE` 分批 `embed([...])`，组装 `MemoryChunk(document_id=..., version=target_version, chunk_index=..., content=..., source_meta=..., embedding=..., embedding_model_id=config.model_id, embedding_profile_hash=embedder.profile_hash)`。
   - **事务内原子替换**：`transaction.atomic()` + `select_for_update().get(pk=document_id)`，复核 `doc.version == target_version and doc.vectorization_status == 'processing'`，不满足直接丢弃（返回 `False`，不动分块）；满足则 `doc.chunks.all().delete()` → `MemoryChunk.objects.bulk_create(..., batch_size=100)` → 更新 `active_version=target_version`、`vectorization_status='ready'`、`chunk_count=len(chunk_models)`、`error_message=''`、`updated_at`。
   - **失败保护**：捕获 `ChunkingError` / `ChunkLimitError` / `EmptyDocumentError` / `ModelConfigurationError` / `EmbeddingError` / `SoftTimeLimitExceeded` / 其他非预期异常，统一映射为**固定英文安全文案**（按异常类别给简短英文原因，如 `'Embedding service unavailable.'`、`'Content exceeds maximum chunk count.'`，必要时附异常类名；不拼原始响应或正文），且仅在 `pk + version=target_version + vectorization_status='processing'` 匹配时 `.update(vectorization_status='failed', error_message=..., updated_at=...)`；保留旧分块和 `active_version` 不动。日志只记英文事件、id、version、异常类名。
4. 在 `services/__init__.py` 导出 `dispatch_memory_vectorize` 等供子项 2 Service 调用的公开符号，避免循环 import（Service 内延迟导入或包入口导入，注意 mock 路径）。

## 交付内容与验收标准

- 单测覆盖：认领失败直接跳过、正常原子替换（删旧插新且 `active_version=target_version`）、执行期间版本已递增丢弃结果、Embedding/分块失败只标 `failed` 且旧分块保留、投递失败条件更新 `failed`、所有落库 `error_message` 为英文。
- 测试不连真实 Redis Broker 或第三方 Embedding API（全部 mock）。
