# 09 Artifact Service 产物管理

| 项目 | 内容 |
| --- | --- |
| 文档状态 | Draft |
| 模块定位 | 统一管理任务执行生成的文档、代码、日志和报告 |
| 关联文档 | [03 Task Center](./03-task-center.md)、[06 Worker Runtime](./06-worker-runtime-adapters.md)、[AI 助手产物管理与 SSE 独立推送设计](../ai-assistant-artifact-management-design.md) |

## 1. 目标

- 任务生成的文件统一进入 Artifact Service，不散落在 Worker 本地磁盘。
- 产物与 Task、Execution 关联，能够回溯是哪一次执行生成。
- 前端通过受控 API 获取产物和下载入口，不直接接触对象存储凭证。
- 产物区与普通 ADK 对话内容分离，避免把生成文件混入普通聊天消息。

## 2. 产物元数据

```json
{
  "artifact_id": "123",
  "task_id": "task-001",
  "execution_id": "execution-001",
  "filename": "report.md",
  "file_type": "document",
  "mime_type": "text/markdown",
  "storage_key": "artifacts/task-001/report.md"
}
```

文件本身存放在 MinIO，`TaskArtifact` 记录文件元数据和关联关系。

| 字段 | 说明 |
| --- | --- |
| `task_id` | 产物所属任务 |
| `execution_id` | 生成产物的具体执行，支持多次执行的历史区分 |
| `storage_key` | 对象存储键，不对前端暴露内部存储细节 |
| `file_type` / `mime_type` | 展示与下载所需类型信息 |

建议补充大小、摘要和创建时间等通用元数据，具体字段在实施时与对话产物模型对齐，避免两套产物表能力不一致。

## 3. 存储与访问

```text
Worker / Agent 生成文件
        |
Artifact Service 保存
        |
   +----+----+
   |         |
 MinIO    PostgreSQL
 文件正文   TaskArtifact 元数据
   |         |
   +----+----+
        |
Artifact API（鉴权）
        |
前端产物区 / 下载
```

- 对象存储使用私有 Bucket，访问经过后端鉴权。
- 下载、文件名处理、失败补偿等可复用现有产物方案的思路，见 [AI 助手产物管理与 SSE 独立推送设计](../ai-assistant-artifact-management-design.md)。
- Worker 生成的文件需要跨设备回传，上传通道与执行事件分离，大文件不通过事件流或 MCP 响应传输。

## 4. 与对话产物方案的关系（待确认）

现有方案中，AI 助手对话产物归属 `ChatSession`；本方案的任务产物归属 Task / Execution。两者需要明确：

1. 是否共用 MinIO 适配层、Bucket 和下载鉴权机制。
2. 元数据模型是统一表增加归属类型，还是保持两张表并共享存储与下载能力。
3. 前端产物区组件能否复用，展示维度从会话扩展为任务。

首版建议优先复用存储和鉴权能力，归属模型按业务分别维护；最终选型在实施前定稿，避免重复建设两套存储栈。

## 5. 生命周期与清理

- 产物默认随 Task 保留，删除任务时按会话产物方案同样的原则处理元数据与对象清理。
- 执行失败时已上传的有效产物保留并标记来源，便于排障。
- 清理任务需要幂等，并避免误删正在上传的对象。
- 日志类产物可以设置保留策略，但不能只依赖对象存储生命周期删除仍被数据库引用的文件。

## 6. 第一阶段范围

- M1 至少支持执行结果与日志的关联查询。
- M2 完整整合 Artifact 与执行历史，支撑 Architect / Builder / Reviewer 之间交接文档和报告。
- 不在首版实现在线代码编辑器、ZIP 内容浏览等复杂预览能力。
