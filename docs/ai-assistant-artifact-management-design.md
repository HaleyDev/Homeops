# AI 助手产物管理与 SSE 独立推送设计

| 项目 | 内容 |
| --- | --- |
| 状态 | Draft，本文仅完成设计，尚未实施业务代码、迁移或部署变更 |
| 所属后端 App | `ai_assistant` |
| 前端范围 | `frontend/web` 现有 AI 助手页面，不新增路由和全局 Store |
| 新增基础设施 | MinIO；可选一次性 Bucket 初始化任务 |
| 关联文档 | [ADK 与前端 SSE 对话现状](adk-sse-chat-current-state.md)、[ADK Skills 集成设计](adk-skills-integration-design.md)、[Process Trace 设计](ai-assistant-process-trace-design.md) |

> 本文基于当前仓库静态代码和配置编写。当前后端使用 `google-adk==2.11.0`，前端是 Vue 3 + Vben Admin，不是 React。示例中的接口、事件和字段以本文为项目内契约来源；实施时需用当前 ADK 版本的单元测试锁定 `FunctionResponse` 和 `ToolContext` 行为。

## 1. 背景、目标与范围

### 1.1 当前实现

Homeops 已具备完整的 AI 对话基础链路：

- `ChatSession` 和 `ChatMessage` 保存业务会话与消息，均位于 `ai_assistant`。
- `POST /api/ai/chat/` 使用 JWT 鉴权，通过 `StreamingHttpResponse` 返回 SSE。
- 后端以同步生成器桥接 ADK 异步事件流，`TurnStreamCollector` 已处理文本、思考、工具调用和工具响应。
- 当前 SSE 事件为 `session`、`text`、`thinking`、`tool_call`、`tool_response`、`done`、`error`。
- 业务会话与 ADK Session 当前使用相同的 `session_id`，但分别服务于页面历史和 Agent 上下文。
- 前端使用 `fetch + ReadableStream` 读取 POST SSE，不能替换为只支持 GET 且不能自定义 Bearer 请求头的原生 `EventSource`。
- 当前只有知识库和 Skill Hub 的本地磁盘文件存储，没有 MinIO、S3 SDK 或业务产物表。
- 当前部署已有 PostgreSQL、Redis、Elasticsearch、backend 和 celery-worker，没有对象存储服务。

当前缺口是：Agent 生成的文件没有统一的业务所有者、持久化元数据、独立实时事件、历史查询和受控下载入口。

### 1.2 本期目标

1. 文件正文存入私有 MinIO Bucket，产物元数据存入现有 PostgreSQL。
2. 产物归属现有 `ChatSession`，通过会话确定用户，不复制一套用户会话体系。
3. Agent 通过自定义 ArtifactTool 或生成 Tool 内部的 ArtifactService 保存产物，不使用 ADK Artifact Service 作为业务产物库。
4. 复用当前 POST SSE 连接，新增 `artifact_created` 事件，保留现有聊天和 Process Trace 协议。
5. 聊天区不插入文件卡片，产物在独立区域展示；工具过程仍可按现有能力折叠展示。
6. 页面刷新、切换会话或 SSE 断线后，可通过 HTTP 接口重新查询产物。
7. 下载必须经过 Django JWT 鉴权和会话归属校验，前端不持有 MinIO 凭证。
8. 上传、数据库、SSE 和会话删除之间具有明确的失败补偿与清理语义。

### 1.3 非目标

- 不新建 `artifact` Django App，不迁移现有 `ChatSession` 或 ADK Session。
- 不把现有 `text`、`done` 等事件重命名为 `message_delta`、`turn_completed`。
- 不在 SSE、模型参数或 `ChatMessage.content` 中传递 Base64 和完整文件正文。
- 不让模型直接提交大图片、ZIP 的 Base64；二进制文件由实际生成 Tool 直接交给 ArtifactService。
- 不在首版实现在线代码编辑器、ZIP 内容浏览、Office 预览或公开分享链接。
- 不在首版引入新的前端 UI 库、预览库、Pinia Store、路由或权限体系。
- 不因为本功能迁移 ASGI，也不把当前交互式 SSE 对话改造成 Celery 轮询任务。
- 不顺带重构现有多会话流式状态、ADK 历史补偿或知识库存储。

### 1.4 验收标准

- 生成一个文本产物后，MinIO 中存在正文，PostgreSQL 中存在对应元数据，前端产物区只出现一项。
- 同一次工具响应即使被 ADK 聚合或重复投递，同一 `artifact_id` 只推送和渲染一次。
- `artifact_created` 不进入聊天气泡正文，也不重复生成第二张产物卡片。
- `tool_call` SSE 和 `ChatMessage.tool_calls` 不包含文本产物的 `content`、Base64 或完整文件正文。
- 断开 SSE 后，已提交的产物仍可通过列表接口恢复；未成功保存的产物不会收到成功事件。
- 其他用户查询会话产物或下载产物时得到 404，不能通过猜测 UUID 越权。
- 上传成功但数据库写入失败时执行对象清理；清理失败可由对账任务回收。
- 删除会话后元数据级联删除，MinIO 对象最终清理，任务重复执行不会产生额外副作用。
- 开发与生产 Compose 均能启动私有 MinIO，应用重启后文件不丢失。

## 2. 核心决策与职责边界

### 2.1 项目化决策

| 主题 | 本方案决策 |
| --- | --- |
| App 归属 | 扩展 `ai_assistant`，产物是聊天会话的从属资源 |
| 业务会话标识 | 使用 `ChatSession.session_id`，ArtifactTool 从服务端注入的 ADK Session State 读取 |
| 用户归属 | 通过 `Artifact.session.user` 判定，不保存可漂移的 `user_id` 字符串 |
| 文件来源 | 小型 UTF-8 文本可经模型 Tool 参数；图片、ZIP 等由生成 Tool 内部直接保存 |
| 元数据权威 | PostgreSQL `Artifact`；不依赖 SSE 历史或 `ChatMessage.tool_calls` 恢复产物 |
| 文件权威 | MinIO 私有 Bucket；数据库只保存 `object_key`，不保存永久 URL |
| 实时协议 | 保留现有事件，新增 `artifact_created`；`tool_response` 继续服务 Process Trace |
| 下载方式 | 首版由 Django 代理 MinIO 文件流，稳定路径为 `/api/ai/artifacts/{artifact_id}/download/` |
| 前端请求 | 普通列表使用全局 `requestClient`；下载使用其 `download` 能力；SSE 继续用现有专用 fetch |
| 清理 | 失败即时补偿 + Celery 幂等删除 + 定期孤立对象对账 |

### 2.2 模块职责

| 模块 | 职责 | 明确不负责 |
| --- | --- | --- |
| Google ADK | Agent 执行、Tool 调用、FunctionResponse | 业务权限、业务产物历史 |
| ArtifactTool | 校验模型输入、读取可信上下文、调用 ArtifactService | 自行拼接用户或会话 ID |
| 生成类 Tool | 生成图片、ZIP 等 bytes/临时文件并调用 ArtifactService | 将大文件 Base64 交给模型 |
| `MinIOArtifactStorage` | 上传、读取、删除、列举对象 | 创建业务数据库记录 |
| `ArtifactService` | 会话鉴权、文件校验、对象键、元数据落库、失败补偿 | ADK 事件解析 |
| `TurnStreamCollector` | 识别工具结果、去重并输出结构化 StreamEvent | 上传文件或查询 MinIO |
| Django API | 列表、归属校验、代理下载 | 将对象存储细节暴露给前端 |
| Vue 产物区 | 实时合并、历史恢复、类型展示、下载和状态反馈 | 把产物写入聊天正文 |

## 3. 总体架构与业务流程

### 3.1 架构

```text
Vue 3 + Vben Admin
  ├─ POST /api/ai/chat/ ───────────────┐
  ├─ GET sessions/{id}/artifacts/ ────┤ HTTP + JWT
  └─ GET artifacts/{id}/download/ ─────┤
                                       v
                         Django ai_assistant
                    ┌──────────────┴──────────────┐
                    │ ChatView / Artifact API     │
                    │ services.chat_stream        │
                    │ TurnStreamCollector         │
                    └──────────────┬──────────────┘
                                   │ ADK Event
                              ADK Runner / Agent
                                   │
                     ┌─────────────┴─────────────┐
                     │ ArtifactTool / 生成 Tool  │
                     └─────────────┬─────────────┘
                                   v
                            ArtifactService
                             ┌─────┴─────┐
                             v           v
                    MinIOArtifactStorage  Artifact ORM
                             │           │
                             v           v
                           MinIO      PostgreSQL
                                   │
                    FunctionResponse │
                                   v
                    tool_response + artifact_created
                                   │
                    ┌──────────────┴──────────────┐
                    v                             v
             现有 Process Trace              独立产物区域
```

### 3.2 创建与推送时序

1. 前端创建或选择业务 `ChatSession`，再发起 `POST /api/ai/chat/`。
2. `ChatView` 已完成 JWT 和 `session_id + request.user` 归属校验。
3. 后端创建本轮 Runner 时，通过 Agent 回调把已鉴权的业务 `session_id` 写入 ADK Session State，键名为 `business_conversation_id`。
4. Agent 决定保存文件：
   - 文本：调用 `save_generated_file`。
   - 二进制：实际生成 Tool 在内部调用 ArtifactService，不让模型传递完整 Base64。
5. ToolContext 提供 ADK 注入的 `user_id`；ArtifactService 再用 `user_id + business_conversation_id` 查询 `ChatSession`，不信任任何模型传入的归属字段。
6. ArtifactService 先生成 `artifact_id` 和安全 `object_key`，校验文件后上传 MinIO。
7. 上传成功后创建 Artifact 记录并提交数据库事务。
8. 数据库写入失败时删除刚上传的对象；删除失败记录英文错误日志并交由对账任务处理。
9. 只有数据库提交成功，Tool 才返回带 `event_type=artifact_created` 的结果。
10. ADK 产生 FunctionResponse，Collector 先保留现有 `tool_response`，再额外产生一个去重后的 `artifact_created`。
11. 前端将工具记录留给 Process Trace，将产物事件写入对应会话的产物缓存，不修改聊天正文。
12. 本轮结束时仍发送现有 `done`，其中继续包含 `assistant_message`，以满足现有前端 Promise 完成契约。

### 3.3 关键时序结论

- **MinIO 成功、数据库失败**：无有效业务产物，立即补偿删除，不发成功事件。
- **数据库成功、SSE 断开**：产物仍然有效，不回滚；前端通过列表接口恢复。
- **产物事件已发、`done` 前助手消息保存失败**：发送现有 `error`，已创建产物保留并可重新查询。
- **用户 abort**：已提交的产物不删除； abort 不证明服务端 Tool 已停止，不能据此推断没有后续产物。
- **重复 FunctionResponse**：Collector 以 `artifact_id` 去重；前端也按同一字段幂等合并。

### 3.4 刷新与历史恢复

SSE 只是实时通知，不是产物存档。页面打开会话时并行执行：

- 读取 `ChatMessage` 历史，恢复聊天区。
- 读取 Artifact 分页列表，恢复产物区。
- 内存中已有该会话产物时先展示缓存，同时在 `done` 或 `error` 后做一次列表对账。
- 不自动重试原 POST 对话请求，避免重复用户消息、Agent 执行和产物创建。

## 4. 数据库设计

### 4.1 表清单

| Model | 数据库表 | 所属 App | 用途 | 生命周期 |
| --- | --- | --- | --- | --- |
| `Artifact` | `ai_assistant_artifact` | `ai_assistant` | 保存一次生成文件的业务元数据 | 随会话创建，随会话删除元数据，对象异步清理 |

不新增 PostgreSQL 扩展，不需要历史数据回填。现有 `ChatMessage.tool_calls` 只用于调用审计，不迁移为产物列表。

### 4.2 字段设计

| 字段 | Django / PostgreSQL 类型 | null / blank | 默认值 | 含义与校验 |
| --- | --- | --- | --- | --- |
| `id` | `UUIDField` / `uuid` | 否 / 否 | `uuid.uuid4` | 主键，上传前生成 |
| `session` | `ForeignKey(ChatSession)` / `uuid` | 否 / 否 | 无 | `related_name="artifacts"`，`on_delete=CASCADE` |
| `filename` | `CharField(255)` / `varchar(255)` | 否 / 否 | 无 | 清理后的展示文件名，只含 basename |
| `artifact_type` | `CharField(32)` / `varchar(32)` | 否 / 否 | 无 | `image/document/code/archive/other` |
| `mime_type` | `CharField(128)` / `varchar(128)` | 否 / 否 | 无 | 服务端白名单确定的 MIME |
| `object_key` | `CharField(512)` / `varchar(512)` | 否 / 否 | 无 | MinIO 对象键，全局唯一，不返回前端 |
| `size` | `BigIntegerField` / `bigint` | 否 / 否 | 无 | 字节数，必须大于 0，不超过配置上限 |
| `sha256` | `CharField(64)` / `varchar(64)` | 否 / 否 | 无 | 小写十六进制摘要，用于完整性和 ETag |
| `metadata` | `JSONField` / `jsonb` | 否 / 是 | `{}` | 内部扩展信息，如来源 Tool、图片尺寸；不直接暴露 |
| `created_at` | `DateTimeField` / `timestamptz` | 否 / 否 | 创建时间 | 不可变创建时间 |

模型不设置 `updated_at`：首版产物不可变，不提供覆盖上传和原地修改。表中只保存已经上传并提交成功的 READY 产物，不保存 UPLOADING 或 FAILED 占位记录，因此首版不需要 `status` 字段。`metadata` 只承载非核心扩展数据，大小限制为 4 KiB，并校验允许键；核心业务字段不得移入 JSONB。

### 4.3 约束、索引和排序

| 类型 | 定义 | 原因 |
| --- | --- | --- |
| Primary Key | `id` | 对外产物标识和 SSE 去重键 |
| Foreign Key | `session -> ai_assistant_chatsession`，`CASCADE` | 与业务会话共享生命周期 |
| UniqueConstraint | `object_key` | 防止两个元数据记录指向同一对象 |
| CheckConstraint | `size > 0` | 首版不保存空文件 |
| Index | `(session, -created_at, -id)` | 支持单会话倒序分页和稳定 tie-breaker |

列表固定按 `-created_at, -id` 排序。UUID 只用于稳定排序，不表示时间顺序。相同文件允许被不同轮次重复生成，不对 `(session, filename, sha256)` 加唯一约束。

### 4.4 所有权与对象路径

不单独保存 `user_id` 或第二个 User ForeignKey。所有查询统一经过：

```text
Artifact.session.user == request.user
```

这样可避免会话被修正归属后，产物上的冗余用户字段仍指向旧用户。Bucket 与对象键定义为：

```text
Bucket: ai-artifacts

users/
  {user_id}/
    sessions/
      {session_id}/
        artifacts/
          {artifact_id}/
            {safe_filename}
```

`safe_filename` 由服务端清理，对象键不包含模型提供的目录、`..`、反斜杠、控制字符或绝对路径。Bucket 名称不出现在 `object_key` 中，也不在 API 中暴露。

### 4.5 删除与保留

- 首版不提供单独删除 Artifact 的公开 API。
- 有效产物不按 SSE 连接生命周期删除，默认保留到所属会话删除。
- 删除会话时，服务层先收集对象键，再删除会话并级联删除元数据。
- 数据库提交后，通过 `transaction.on_commit()` 向现有 `celery` 队列投递幂等对象删除任务。
- 删除任务只携带对象键列表，不传 Model、请求对象或凭证；对象不存在也视为成功。
- 投递或删除失败不会恢复已删除的会话，记录英文错误并由对账任务兜底。
- 每小时对账一次，仅删除“数据库无引用且创建时间超过 24 小时”的对象，避免误删正在上传的新对象。
- MinIO Bucket Lifecycle 可作为额外容量保护，但不能替代数据库归属和应用清理逻辑。

### 4.6 表与入口读写关系

| 入口 | Artifact 表操作 | MinIO 操作 |
| --- | --- | --- |
| ArtifactTool / 生成 Tool | 上传成功后 INSERT | 上传对象，失败时补偿删除 |
| GET 会话产物列表 | 按会话和当前用户 SELECT | 无 |
| GET / HEAD 产物下载 | 按产物和当前用户 SELECT | 读取并关闭对象响应 |
| DELETE 会话 | 随会话 CASCADE DELETE | 提交后异步幂等删除 |
| Celery 孤立对象对账 | 查询仍被引用的 object_key | 列举并删除超过宽限期的无引用对象 |

## 5. 存储与 ArtifactService

### 5.1 存储适配器

在 `ai_assistant/storage.py` 新增 `MinIOArtifactStorage`，对上层只暴露以下能力：

- `put_object(object_key, stream, size, content_type)`：流式上传并设置服务端元数据。
- `open_object(object_key)`：返回可关闭的对象响应和长度等必要信息。
- `delete_object(object_key)`：幂等删除。
- `delete_objects(object_keys)`：批量幂等删除，供 Celery 使用。
- `list_object_keys(prefix, older_than)`：供限量对账使用。
- `ensure_bucket()`：只由显式初始化流程调用，不在每次上传时重复检查。

首版选择官方 `minio` Python SDK，而不是引入 Django Storage 全栈抽象。AI 产物需要明确的流式响应、对象清理和线程边界，直接封装所需最小接口更轻量。未来若切换 S3，可替换此适配器，不影响 ArtifactService 和 API。

### 5.2 服务接口

在 `ai_assistant/artifact_services.py` 提供两类入口：

```text
create_from_bytes(user_id, session_id, filename, content,
                  artifact_type, mime_type, source_tool, metadata)

create_from_stream(user_id, session_id, filename, stream, size,
                   artifact_type, mime_type, source_tool, metadata)
```

共同流程：

1. 同步数据库上下文中按 `session_id + user_id` 读取 ChatSession，不存在则抛出安全的权限/不存在异常。
2. 清理文件名，校验扩展名、业务类型、MIME、大小和内容签名。
3. 生成 UUID、对象键和 SHA-256；流式输入同时写临时文件，避免大文件常驻内存。
4. 在 ADK 异步环境中，通过 `sync_to_async(..., thread_sensitive=False)` 或等效线程池调用同步 MinIO SDK。
5. Django ORM 使用异步 ORM，或用 `sync_to_async(..., thread_sensitive=True)` 包装短小数据库事务。
6. 上传成功后执行单条 Artifact INSERT；不在数据库事务内执行慢速 MinIO 网络调用。
7. 返回只含公开字段的 Artifact DTO，不返回 `object_key`、凭证或 MinIO 内网地址。

### 5.3 文件限制

| 项目 | 首版规则 |
| --- | --- |
| 通用产物大小 | 大于 0，最大 50 MiB，可通过环境变量调整 |
| 模型文本 Tool 参数 | UTF-8 编码后最大 1 MiB，避免模型上下文和 SSE 工具记录膨胀 |
| 文本类型 | Markdown、TXT、Python、JavaScript、TypeScript、JSON |
| 二进制类型 | PNG、JPEG、WebP、ZIP，由专用生成 Tool 保存 |
| 主动内容 | 不提供 SVG、HTML、JavaScript 的 inline 预览；代码仅作为下载文件 |
| 文件名 | basename、去控制字符、1～255 字符、扩展名与声明类型匹配 |
| MIME | 由服务端映射，不接受模型任意声明 |
| 二进制校验 | 校验大小及文件签名；扩展名和 MIME 不能单独证明安全 |
| 元数据 | 只允许约定键，最大 4 KiB，不写文件正文和敏感配置 |

首版不支持空文件。生成 Tool 失败时不得用空文件占位。文本 Tool 的输入内容会进入 ADK 工具历史，因此必须执行更严格的 1 MiB 限制。

### 5.4 一致性边界

数据库和 MinIO 不能共享 ACID 事务，采用“先文件、后元数据、失败补偿”：

- 只有对象上传完成才插入元数据。
- INSERT 失败立即删除对象；补偿失败只记录安全上下文，不返回成功。
- 元数据提交后不再因为 SSE 推送失败而删除对象。
- 对账只处理超过宽限期的无引用对象，防止上传中与提交前被误删。
- 下载时数据库记录存在但对象不存在，返回 404 并记录英文错误，不伪造空文件。

## 6. ADK ArtifactTool 与可信上下文

### 6.1 业务上下文注入

当前 `get_runner()` 每轮新建 Agent/Runner，这为按轮次绑定业务上下文提供了直接入口。实施时调整为：

1. `chat_stream()` 将已经鉴权的 `session_id` 传给 `get_runner()`。
2. `create_agent()` 注册 `before_agent_callback`。
3. 回调每轮写入 `callback_context.state["business_conversation_id"]`。
4. ArtifactTool 同时读取 `tool_context.user_id` 和上述 Session State。
5. ArtifactService 再次以二者查询业务会话，形成最终权限边界。

不使用 `app:` 前缀，因为该值是单个会话状态，不是全局 App 状态；也不使用 `temp:`，因为产物 Tool 需要在当前会话工具调用链中读取。不能让模型填写 `business_conversation_id`，也不能仅凭“当前恰好同 ID”就跳过业务会话校验。

### 6.2 文本 Tool 契约

Tool 名沿用需求中的 `save_generated_file`，参数为：

| 参数 | 来源 | 规则 |
| --- | --- | --- |
| `filename` | 模型 | 文件名和扩展名经服务端校验 |
| `content` | 模型 | UTF-8 文本，最大 1 MiB |
| `file_type` | 模型 | 仅允许 `markdown/text/python/javascript/typescript/json` |
| `tool_context` | ADK 注入 | 不出现在模型可填参数中 |

`file_type` 同时决定 `artifact_type`、MIME 和允许的扩展名，示例：

| file_type | artifact_type | MIME |
| --- | --- | --- |
| `markdown` | `document` | `text/markdown; charset=utf-8` |
| `text` | `document` | `text/plain; charset=utf-8` |
| `python` | `code` | `text/x-python; charset=utf-8` |
| `javascript` | `code` | `text/javascript; charset=utf-8` |
| `typescript` | `code` | `text/plain; charset=utf-8` |
| `json` | `document` | `application/json; charset=utf-8` |

JSON 还需执行解析校验。文本内容必须严格 UTF-8，不自动转码后静默保存。

### 6.3 二进制 Tool 契约

图片和 ZIP 的生成 Tool 按以下方式实现：

1. Tool 自己调用图像库、打包逻辑或外部生成服务，获得 bytes 或临时文件。
2. 在同一个 Tool 内部调用 `create_from_stream`，不把正文回传给模型再保存一次。
3. 对外 FunctionResponse 与文本 Tool 使用相同的 `artifact_created` 业务结果。
4. 图像生成库、压缩库或外部服务不在本设计默认引入；只有实际增加某类生成能力时单独评估依赖。

### 6.4 Tool 返回结果

成功结果：

```json
{
  "event_type": "artifact_created",
  "artifact_id": "7de2f20b-92f0-4c1f-a757-e4f3df0a7a48",
  "session_id": "1c8d20af-e473-4214-8f8a-c78c8cb253f7",
  "filename": "report.md",
  "file_type": "document",
  "mime_type": "text/markdown; charset=utf-8",
  "size": 10240,
  "download_url": "/api/ai/artifacts/7de2f20b-92f0-4c1f-a757-e4f3df0a7a48/download/",
  "created_at": "2026-12-08T10:00:00Z"
}
```

失败结果不包含 `event_type`：

```json
{
  "status": "error",
  "error_code": "artifact_storage_unavailable",
  "error_message": "The artifact could not be saved. Please try again later."
}
```

失败时 Collector 仍按现有规则将 Tool 标记为 `error`，但不发送 `artifact_created`。主动异常、错误代码和日志均使用英文；模型可根据安全错误信息向用户解释保存失败。

## 7. ADK Event 识别与 SSE 分流

### 7.1 保持现有协议兼容

不采用需求示例中的另一套事件名，项目映射如下：

| 业务含义 | 本项目事件 | 处理方式 |
| --- | --- | --- |
| 会话开始 | `session` | 保持不变 |
| 普通回复增量 | `text` | 保持不变，不改为 `message_delta` |
| 思考增量 | `thinking` | 保持不变 |
| 工具开始 | `tool_call` | 保持不变 |
| 工具完成 | `tool_response` | 保留给 Process Trace |
| 产物创建 | `artifact_created` | 新增，独立产物区 |
| 本轮完成 | `done` | 保持不变，不改为 `turn_completed` |
| 本轮失败 | `error` | 保持不变 |

`function_response` 是 ADK Part 类型，`event_type` 是 Tool 返回字典中的业务标记，`artifact_created` 是最终 SSE 事件名，三者不能混为一谈。ADK 本身没有内置 `artifact_created` Part。

### 7.2 Collector 处理规则

`TurnStreamCollector` 在现有逻辑上扩展，而不是在 `services.py` 另写一套 Part 遍历：

1. `function_call` 仍只在非 partial 聚合事件处理。
2. 在 `_start_tool_call()` 保存参数和发出 `tool_call` **之前**，对产物 Tool 参数做专门脱敏：删除 `content`、文件 bytes、Base64 等正文字段，只保留 `filename`、`file_type` 和 `content_omitted=true` 等安全摘要。现有代码会原样保存并推送 `call.args`，不增加此步骤会把文本文件正文同时写入 SSE 和 `ChatMessage.tool_calls`，直接违反产物分离目标。
3. `function_response` 仍先完成 Tool 记录并发出 `tool_response`。
4. 仅当 Tool 名属于产物 Tool 白名单，且结果为有 `event_type=artifact_created` 的字典时，继续识别产物。
5. 校验必填字段、UUID、正数大小、稳定下载路径以及 `session_id` 是否等于本轮业务会话。
6. Collector 保存本轮已发送的 `artifact_id` 集合；重复结果不再发送产物事件。
7. 同一 Event 含多个 Part 时逐个处理，不因为遇到一个 Part 就跳过后续 Part。
8. FunctionResponse 不会被当作 `text` 发送；现有分支顺序已经保证这一点。
9. 无法通过校验的产物结果只保留 Tool 错误/审计信息，记录英文安全日志，不向前端发送伪造产物卡片。

建议 `_complete_tool_call()` 调整为返回一组 StreamEvent，或由新方法组合 `tool_response` 与可选 `artifact_created`，避免为了两种事件破坏现有工具配对逻辑。无论采用哪种结构调整，参数脱敏都必须发生在统一的 FunctionCall 收集入口，不能只隐藏前端字段。

### 7.3 SSE 帧

```text
event: artifact_created
data: {"artifact_id":"7de2f20b-92f0-4c1f-a757-e4f3df0a7a48","session_id":"1c8d20af-e473-4214-8f8a-c78c8cb253f7","filename":"report.md","file_type":"document","mime_type":"text/markdown; charset=utf-8","size":10240,"download_url":"/api/ai/artifacts/7de2f20b-92f0-4c1f-a757-e4f3df0a7a48/download/","created_at":"2026-12-08T10:00:00Z"}

```

SSE 只包含元数据，不包含 `object_key`、文件正文、Base64、永久预签名 URL、MinIO Bucket 或凭证。`event_type` 在适配层消费，不需要在 SSE 数据里重复传递。

### 7.4 去重、断线和终态

- 后端去重范围是单次 `TurnStreamCollector`，前端去重范围是对应会话产物集合。
- `done` 只表示本轮 Agent 与助手消息持久化完成，不表示产物是本轮才首次可查询。
- `error` 或网络 EOF 不清理已经收到的产物。
- `done`、`error` 后前端执行一次 GET 对账；abort 后可立即对账，重新进入会话时再次查询。
- 首版不新增 SSE `Last-Event-ID` 重放，因为 Artifact 表已经提供可靠恢复来源。

## 8. HTTP 接口契约

### 8.1 接口清单

| 方法 | 路径 | 用途 | 认证与权限 | 成功响应 |
| --- | --- | --- | --- | --- |
| GET | `/api/ai/sessions/{session_id}/artifacts/` | 查询会话产物 | JWT，且会话属于当前用户 | 200，普通成功信封 |
| GET | `/api/ai/artifacts/{artifact_id}/download/` | 下载产物 | JWT，且产物会话属于当前用户 | 200，文件流，无成功信封 |
| HEAD | `/api/ai/artifacts/{artifact_id}/download/` | 获取下载头 | 同上 | 200，无响应正文 |

路由在 `ai_assistant/urls.py` 内注册，全局仍只通过现有 `/api/ai/` 挂载。列表可作为 `ChatSessionViewSet` 的 `@action(detail=True)`；下载使用独立 APIView。首版不提供 POST、PATCH、PUT、DELETE Artifact API。

### 8.2 查询参数与分页

| 参数 | 类型 | 必填 | 默认值 | 规则 |
| --- | --- | --- | --- | --- |
| `page` | integer | 否 | 1 | 大于等于 1 |
| `page_size` | integer | 否 | 20 | 1～100 |

非法分页返回 400。跨用户会话按现有 ChatSession 行为返回 404，避免暴露资源存在性。

成功传输层响应：

```json
{
  "code": 0,
  "data": {
    "items": [
      {
        "artifact_id": "7de2f20b-92f0-4c1f-a757-e4f3df0a7a48",
        "session_id": "1c8d20af-e473-4214-8f8a-c78c8cb253f7",
        "filename": "report.md",
        "file_type": "document",
        "mime_type": "text/markdown; charset=utf-8",
        "size": 10240,
        "download_url": "/api/ai/artifacts/7de2f20b-92f0-4c1f-a757-e4f3df0a7a48/download/",
        "created_at": "2026-12-08T10:00:00Z"
      }
    ],
    "total": 1,
    "page": 1,
    "page_size": 20
  },
  "message": "OK"
}
```

前端全局 `requestClient` 会自动解包 `data`，调用方类型直接是 `{items,total,page,page_size}`，不得再次读取 `.data.items`。现有 AI 会话接口使用的专用 `aiRequestClient` 保持不变，新产物普通 API 使用 `#/api/request` 的全局客户端，以获得统一解包、刷新令牌和错误处理。

### 8.3 下载响应

首版选择 Django 代理，而不是直接 302 到 MinIO，原因是：

- 当前认证为 Bearer JWT，直接 `<a href>` 不会自动携带 Authorization。
- 浏览器 fetch 跟随跨源 302 还涉及 MinIO CORS 和外部地址配置。
- 代理方式使 MinIO 只需位于后端内网，前端始终只接触 Django 稳定 URL。

响应头：

- `Content-Type`：数据库中的 MIME。
- `Content-Length`：数据库记录与对象响应一致的长度。
- `Content-Disposition: attachment`，同时提供安全 ASCII fallback 和 RFC 5987 `filename*`。
- `ETag`：使用 SHA-256。
- `Cache-Control: private, no-store`。
- `X-Content-Type-Options: nosniff`。

MinIO 响应和 Django StreamingHttpResponse 都必须在正常、异常和客户端断开路径关闭。首版前端以 Blob 下载，因此 50 MiB 上限同时控制浏览器内存占用；未来需要更大文件时，再单独设计“Django 鉴权后签发短期 URL”的两段式下载，不在本次同时保留两套公开契约。

### 8.4 错误语义

| 场景 | HTTP / SSE | 稳定错误代码 | 语义与客户端行为 |
| --- | --- | --- | --- |
| 未认证 | 401 | `not_authenticated` | 复用全局认证和重新登录流程 |
| 会话或产物不属于当前用户 | 404 | `not_found` | 不区分不存在与越权，不泄露对象信息 |
| 分页或参数非法 | 400 | `validation_error` | DRF 英文校验错误，前端保留当前可用数据 |
| 元数据存在但对象缺失 | 404 | `not_found` | 英文 `File not found.`，记录错误，允许重试或对账 |
| MinIO 暂时不可用 | 503 | `artifact_storage_unavailable` | 英文安全消息，前端可重试，不返回空文件 |
| Tool 保存失败 | SSE 中无产物事件 | `artifact_storage_unavailable` 等 Tool 错误码 | 现有 `tool_response.status=error`，模型继续处理或本轮 `error` |
| SSE 已开始后本轮失败 | `event: error` | 沿用现有流内错误契约 | 保留已创建产物，前端随后 GET 对账 |

普通列表使用 `backend.api.ok()` 或 ApiResponseMixin；下载和 SSE 属于特殊协议，不套 `code/data/message`。

## 9. 前端设计

### 9.1 页面结构与组件边界

保留现有 `/ai-assistant` 路由、左侧会话栏和聊天主区，在右侧增加产物区：

```text
AI Assistant
├─ 会话列表
├─ 聊天区域
│  ├─ 用户消息
│  ├─ AI 回复
│  └─ 现有 Process Trace（折叠）
└─ 产物区域
   ├─ 加载 / 空 / 失败状态
   ├─ 文件类型图标
   ├─ 文件名、大小、创建时间
   ├─ 分页
   └─ 下载按钮
```

建议新增：

| 文件 | 职责 |
| --- | --- |
| `web/src/api/ai/artifacts.ts` | Artifact 类型、分页查询、下载 API |
| `views/ai-assistant/components/artifact-panel.vue` | 产物面板、状态展示、分页和下载交互 |
| `views/ai-assistant/use-artifacts.ts` | 按会话缓存、请求序号、实时 upsert、对账和下载状态 |
| `views/ai-assistant/artifact-utils.ts` | 类型图标、字节格式化、严格运行时校验等纯函数 |

`index.vue` 只组合面板、传递当前会话并处理 SSE 路由，不把产物请求和格式化细节全部堆进入口组件。无需修改 `packages/` 或 `internal/`。

### 9.2 状态归属

无新增全局 Store。使用页面级或 composable 内的以下状态：

| 状态 | 位置 | 生命周期 |
| --- | --- | --- |
| `artifactsBySession` | `Map<session_id, ArtifactPageState>` | 页面内按会话缓存，删除会话时清除 |
| 当前页与总数 | 每个会话独立保存 | 切换会话不串页 |
| 加载序号 / AbortController | 每个会话独立保存 | 旧响应不得覆盖新会话或新查询 |
| 实时 artifact_id 集合 | 每个会话集合 | upsert 去重，列表对账后以服务端结果为准 |
| 下载中的 artifact_id | 面板局部 | 防止同一文件重复点击，finally 恢复 |
| Object URL | 单次下载局部 | 点击临时链接触发后立即按浏览器时序释放 |

当前页面允许多个会话后台写消息数组，产物事件也必须捕获发起请求时的 `curSession`，不能读取事件到达时的当前 `sessionId` 来决定归属。

### 9.3 SSE 与历史合并

在 `ChatStreamEventName` 和事件数据类型中增加 `artifact_created`。事件处理顺序为：

1. 若是 `artifact_created`，严格校验 payload，按 `artifact_id` upsert 到 `curSession` 的产物缓存并更新总数，然后结束该事件处理。
2. 若目标会话已加载第一页，新产物按最新优先插入并裁到当前 `page_size`；若正在其他页，只更新总数和新产物提示，不把不可见项硬插入当前页。已存在的 artifact_id 只更新原项，不增加总数。
3. 其他事件继续调用现有 `applyAssistantStreamEvent`，产物事件不得进入消息归一化或聊天正文。
4. `tool_response` 继续进入 Process Trace；即使其结果包含相同 artifact_id，也不渲染产物卡片。
5. `done`、`error` 后执行一次列表对账；对账失败保留实时数据并显示可重试状态，不清空面板。
6. 切换会话时加载目标会话历史产物；请求序号和取消共同防止旧响应覆盖新状态。
7. 页面刷新后完全以列表接口重建产物区，不读取 localStorage 中的文件或 SSE 历史。

### 9.4 下载交互

使用项目已有 `requestClient.download<Blob>(artifact.download_url)`，该客户端会携带 JWT 并复用认证拦截器：

1. 点击后设置该 artifact 的下载 loading，禁止重复提交。
2. 仅在请求成功且返回 Blob 后创建 Object URL。
3. 使用已经展示的 `artifact.filename` 创建临时 `<a download>`，不把后端路径直接作为文件名。
4. 非 2xx 由请求客户端拒绝，不能把错误 JSON 保存成文件。
5. 触发下载后移除临时元素并 `URL.revokeObjectURL()`，finally 清理 loading。
6. 不使用 `window.open()` 直接访问受保护 Django 下载地址，不记录 Blob、文件正文或完整响应。

首版产物按类型展示图标、名称、大小、时间和下载按钮。图片缩略图、Markdown 在线预览和 ZIP 内容预览不在首版开启，避免主动内容、Object URL 生命周期和额外预览依赖扩大范围。

### 9.5 加载、空、错误与响应式

| 状态 | 展示与操作 |
| --- | --- |
| 首次加载 | 面板内骨架或 Spin，聊天区不受影响 |
| 空数据 | 显示“暂无产物”，不显示分页 |
| 加载失败且有缓存 | 保留缓存，显示内联错误和重试按钮 |
| 加载失败且无缓存 | 显示错误空态和重试按钮 |
| 实时新产物 | 插入当前会话集合并去重；后台会话只更新自己的缓存 |
| 下载中 | 当前项显示 loading，其余项仍可操作 |
| 无权限 / 401 | 复用全局认证处理，不展示内部错误响应 |
| 窄屏 | 右侧面板折叠为 Drawer，聊天输入保持可用 |
| 暗色主题 | 使用现有 Vben/Naive UI 颜色变量，不新增硬编码主题 |

桌面右侧建议宽 320 px，可折叠；窄屏使用现有 Naive UI Drawer/Button 等能力，不新增 Element Plus 业务组件。所有图标使用现有 IconifyIcon。

### 9.6 i18n 与权限

- 新增标题、空态、失败、重试、下载、大小和分页文案同时维护 `zh-CN/page.json` 与 `en-US/page.json`。
- 保留现有字符串键 `page.aiAssistant`，新增独立对象键 `page.aiAssistantArtifacts`，避免把原字符串改成对象后破坏路由标题。
- 后端错误需要本地化时按稳定错误代码映射，不匹配英文 message 做分支。
- 无新增路由、菜单和前端访问码。面板可见性不是安全边界，最终权限由 Django 会话归属校验执行。

## 10. 安全、异步与容量约束

### 10.1 安全

- Bucket 必须私有，不设置匿名读写 Policy。
- 前端和 SSE 不暴露 MinIO Access Key、Secret Key、Root 凭证、内网 Endpoint 或永久 URL。
- 生产 backend 使用仅限目标 Bucket 的服务账号，不使用 MinIO Root 账号。
- 列表和下载都先按 `session__user=request.user` 缩小查询范围，再按 UUID 查询。
- 文件名按不可信输入处理，防止路径穿越、响应头注入和控制字符。
- 所有文件以 attachment 下载并设置 nosniff，不在首版 inline 执行 HTML、SVG 或脚本。
- 日志不记录文件正文、Base64、完整模型参数、下载 URL 查询串、密钥或完整第三方响应。
- 日志使用英文，携带 `artifact_id`、`session_id`、`user_id`、`operation`、`duration_ms` 等必要上下文。

### 10.2 异步边界

当前交互式对话必须由同一 Web 请求持续输出 SSE，因此本轮 Agent 不移动到 Celery。需要区分：

- ADK Tool 内的同步 MinIO 调用：线程池包装，避免阻塞 ADK 事件循环。
- Django ORM：异步 ORM 或 `sync_to_async`，事务保持短小。
- 文件生成：流式写临时文件，设置大小和外部调用超时；临时文件读写、SHA-256、图像处理、ZIP 打包等同步 I/O 或 CPU 阻塞工作同样放入受控线程，不阻塞 ADK 事件循环。
- 会话删除后的对象清理、定期对账：复用现有 Celery Worker 和 Beat。
- 不新增第二个 Broker、Queue 或长期 Worker；清理任务路由到现有 `celery` 队列。

### 10.3 SSE 与代理容量

本功能会增加长生成过程中的文件上传时间，但不能把对象存储改动误认为已解决现有长连接风险：

- 当前 uWSGI `harakiri = 60` 可能终止长对话，实施联调前需按验收目标调整。
- 首版以 300 秒作为单轮联调上限，为 `/api/ai/chat/` 配置独立 Nginx `proxy_read_timeout`，并关闭代理缓冲。
- 保持 `Cache-Control: no-cache` 和 `X-Accel-Buffering: no`。
- 验证客户端断开后 ADK 异步生成器、MinIO 响应和临时文件均能关闭。
- WSGI 流式请求仍占用同步 Worker；并发容量按现有四进程实测，不在本设计中虚称已解决。
- 下载接口设置独立超时和大小限制，Nginx 不缓冲整个大文件到内存。

## 11. 新增依赖、配置与部署服务

### 11.1 依赖清单

| 类型 | 名称与版本约束 | 用途 | 替代方案与结论 | 运维成本 |
| --- | --- | --- | --- | --- |
| Python 库 | `minio==7.2.18` | 调用 MinIO/S3 API | `boto3` 能力更大但首版不需要；官方 MinIO SDK 更轻量 | 增加 SDK 升级、超时和连接管理 |
| MinIO 服务 | `minio/minio:RELEASE.2025-10-15T17-29-55Z`，部署时进一步锁定 digest | 私有对象存储 | 本地磁盘不利多实例和独立扩容；外部 S3 可替换 | 持久卷、容量、备份、监控、升级 |
| 可选初始化镜像 | `minio/mc:RELEASE.2025-08-13T08-35-41Z`，部署时进一步锁定 digest | 一次性创建账号、策略和 Bucket | 部署平台预 provisioning 时不需要 | 初始化权限和幂等执行管理 |
| PostgreSQL 扩展 | 无新增 | 现有 JSONB、UUID、索引已足够 | - | - |
| 前端依赖 | 无新增 | 复用 Vben、Naive UI、Iconify、requestClient | - | - |
| 其他长期服务 | 无新增 | 复用 PostgreSQL、Redis、Elasticsearch、Celery | - | - |

实施时执行后端镜像重建，不能在运行容器中临时 `pip install`。MinIO 镜像禁止使用 `latest`；安全升级需重新验证 SDK 和 Compose 健康检查。

### 11.2 环境变量

| 变量 | 使用方 | 说明 |
| --- | --- | --- |
| `MINIO_ROOT_USER` / `MINIO_ROOT_PASSWORD` | minio、初始化任务 | 仅用于服务初始化和管理，不下发前端 |
| `MINIO_ENDPOINT` | backend、celery-worker | 容器内地址，首版为 `minio:9000` |
| `MINIO_ACCESS_KEY` / `MINIO_SECRET_KEY` | backend、celery-worker | 目标 Bucket 的应用服务账号 |
| `MINIO_SECURE` | backend、celery-worker | 开发可为 `false`，生产 TLS 时为 `true` |
| `AI_ARTIFACT_BUCKET` | backend、celery-worker | 默认 `ai-artifacts` |
| `AI_ARTIFACT_MAX_FILE_SIZE` | backend | 默认 `52428800`，即 50 MiB |
| `AI_ARTIFACT_TEXT_TOOL_MAX_SIZE` | backend | 默认 `1048576`，即 1 MiB |
| `AI_ARTIFACT_STORAGE_TIMEOUT_SECONDS` | backend、celery-worker | 默认 60 秒 |
| `AI_ARTIFACT_CLEANUP_GRACE_SECONDS` | celery-worker | 默认 86400 秒 |

所有配置通过 `backend/settings.py` 和环境变量接入，不硬编码密钥。Compose 文件中的 `${VAR}` 由仓库根目录 `.env` 参与插值，服务级 `env_file` 只负责容器运行时环境；实施时需同时核对两种作用域。真实密码不写入文档、Compose 或仓库。

### 11.3 必须新增的部署服务

**唯一必须新增的长期服务是 MinIO。**

在 `docker-compose.dev.yml` 和 `docker-compose.yml` 中增加：

- 服务名：`minio`。
- 启动命令：`server /data --console-address ":9001"`。
- 私有持久卷：`minio-data -> /data`，不能使用容器临时层。
- 健康检查：同时验证 `/minio/health/live` 与 Bucket 初始化后的 ready 状态。
- backend 和 celery-worker 注入相同对象存储配置，并对 MinIO 设置健康依赖。
- 应用仍需对存储暂时不可用做错误处理，`depends_on` 不能替代运行时重试和超时。

端口边界：

| 端口 | 开发 | 生产 |
| --- | --- | --- |
| 9000 S3 API | 默认只在 Compose 内网；宿主调试可绑定 `127.0.0.1` | 只对 backend/celery-worker 内网开放 |
| 9001 Console | 可绑定 `127.0.0.1:9001:9001` | 默认不对公网或普通用户开放，必要时仅管理网访问 |

前端和 Nginx 不需要代理 MinIO，因为首版下载由 Django 代理。

### 11.4 可选一次性初始化任务

可增加 `minio-init` 一次性 Compose 任务，使用 `minio/mc:RELEASE.2025-08-13T08-35-41Z` 并锁定 digest：

1. 等待 MinIO ready。
2. 创建应用服务账号和最小权限策略。
3. 幂等创建 `ai-artifacts` Bucket。
4. 确认没有匿名访问 Policy。
5. 成功退出后再启动依赖它的应用服务。

它不是长期服务，不需要独立扩容。若由部署平台预先完成 Bucket 和账号 provisioning，则不部署该任务；应用不得在每个 Web Worker 启动时并发修改 Bucket Policy。

### 11.5 不需要新增的服务

- 不新增数据库：Artifact 元数据进入现有 PostgreSQL。
- 不新增 Redis 或消息队列：清理复用现有 Celery/Redis。
- 不新增 Celery Worker：现有 Worker 已消费 `celery` 队列并运行 Beat。
- 不新增 Elasticsearch 索引：产物列表走关系查询，不做全文检索。
- 不新增前端服务、ASGI 服务或独立 SSE 服务。
- 不部署 ADK Artifact Service 作为另一套业务存储。

### 11.6 生产运维要求

- 当前 Compose 的单节点 MinIO 是单点，不等于高可用；重要生产数据应使用具备副本/纠删码的 MinIO 部署或外部 S3 兼容服务。
- PostgreSQL 元数据与 MinIO 对象都纳入备份，恢复后执行对象引用对账。
- 监控磁盘容量、对象数、上传/下载/删除失败率、延迟、孤立对象数量和清理任务积压。
- 设置容量告警和保留策略，但不能只依赖 Bucket Lifecycle 清理仍被数据库引用的对象。
- 定期恢复演练验证文件可下载、SHA-256 一致且权限仍有效。
- MinIO 升级、SDK 升级和镜像 digest 变更需经过同一组集成测试。

## 12. 实施改动地图

### 12.1 后端

| 文件 | 计划改动 |
| --- | --- |
| `backend/ai_assistant/models.py` | 新增 Artifact、约束、索引和会话关系 |
| `backend/ai_assistant/migrations/0002_artifact.py` | 新表迁移，不修改已共享的 `0001_initial.py` |
| `backend/ai_assistant/storage.py` | MinIO 最小适配器、路径和响应关闭 |
| `backend/ai_assistant/artifact_services.py` | 校验、上传、落库、DTO 和补偿 |
| `backend/ai_assistant/agent/tools/artifacts.py` | 文本 ArtifactTool 与 Tool 错误契约 |
| `backend/ai_assistant/agent/agent.py` | 注册 Tool，绑定业务会话上下文 |
| `backend/ai_assistant/services.py` | 传递业务会话，保持 SSE 编码和终态 |
| `backend/ai_assistant/streaming.py` | FunctionResponse 分流、校验和 artifact_id 去重 |
| `backend/ai_assistant/serializers.py` | Artifact 只读序列化与稳定下载路径 |
| `backend/ai_assistant/views.py` | 会话产物列表、代理下载、会话删除清理入口 |
| `backend/ai_assistant/urls.py` | 下载路由和嵌套列表 action |
| `backend/ai_assistant/tasks.py` | 幂等对象删除和孤立对象对账 |
| `backend/ai_assistant/tests*.py` | Model、Service、Tool、SSE、API 和清理测试 |
| `backend/backend/settings.py` | MinIO 和产物限制配置、清理调度 |
| `backend/requirements.txt` | 固定 MinIO SDK 版本 |

### 12.2 前端

| 文件 | 计划改动 |
| --- | --- |
| `frontend/web/src/api/ai/index.ts` | 增加 `artifact_created` SSE 类型 |
| `frontend/web/src/api/ai/artifacts.ts` | 列表、下载和 Artifact 类型 |
| `frontend/web/src/views/ai-assistant/index.vue` | 组合产物面板，按发起流会话路由事件 |
| `frontend/web/src/views/ai-assistant/use-artifacts.ts` | 会话缓存、竞态、对账和下载状态 |
| `frontend/web/src/views/ai-assistant/artifact-utils.ts` | 类型展示和 payload 校验纯函数 |
| `frontend/web/src/views/ai-assistant/components/artifact-panel.vue` | 独立产物 UI |
| `frontend/web/src/locales/langs/{zh-CN,en-US}/page.json` | 新增中英文文案 |
| `frontend/web/src/views/ai-assistant/__tests__/` | 纯函数、状态和组件测试 |

### 12.3 部署

| 文件 | 计划改动 |
| --- | --- |
| `docker-compose.dev.yml` | MinIO、持久卷、健康检查、应用配置 |
| `docker-compose.yml` | 生产 MinIO 或外部对象存储配置、内网端口边界 |
| `backend/uwsgi.ini` | 按联调目标调整长连接超时 |
| `frontend/nginx.conf` | SSE 独立超时和下载响应配置 |
| 根目录环境变量示例/部署说明 | 增加脱敏 MinIO 配置，不提交真实凭证 |

## 13. 迁移、发布与回滚

### 13.1 发布顺序

1. 确认本文关键边界，尤其是新增 MinIO、Artifact 表和代理下载方式。
2. 构建包含 `minio==7.2.18` 的后端镜像，前端无新增依赖。
3. 部署并初始化 MinIO、应用账号、私有 Bucket 和持久卷。
4. 在受控步骤执行 `ai_assistant` 新迁移；不得修改 `0001_initial.py` 掩盖结构变化。
5. 先发布兼容旧事件的后端：旧前端会收到但不理解 `artifact_created`，不得影响 `text/tool_response/done`。
6. 发布新前端，再开启 ArtifactTool；可通过配置控制工具注册，便于灰度。
7. 配置 Celery 清理任务、Nginx/uWSGI 超时并执行健康检查。
8. 验证文本生成、断线恢复、越权、下载、会话删除和 MinIO 重启持久化。

当前后端镜像启动命令包含自动迁移，单实例 Compose 可沿用现有发布方式；未来多实例或滚动发布时，应把迁移移到独立步骤，不能让多个 Web Worker 并发迁移。

### 13.2 兼容策略

- 新表是增量变更，旧代码不读取 Artifact，可短期共存。
- 新增 SSE 事件不改变现有事件字段；后端不得同时重命名旧事件。
- ArtifactTool 应在后端适配和 API 就绪后开启，避免已生成文件却没有可用前端恢复入口。
- 列表 API 是新增路径，不影响现有会话和消息接口。

### 13.3 回滚

1. 先关闭 ArtifactTool 注册，停止产生新产物。
2. 回滚前端即可隐藏产物区；后端保留列表和下载可支持已生成文件。
3. 回滚后端时保留 MinIO 数据和 Artifact 表，避免已生成资产不可恢复。
4. 不因代码回滚自动执行 DROP TABLE、删除 Bucket 或清空数据卷。
5. 若必须撤销迁移，先导出元数据并确认所有对象有独立备份；该操作不属于普通回滚。
6. 清理任务回滚后重新启用时，仍依赖 24 小时宽限期和数据库引用检查，不能立即全量删除无引用新对象。

## 14. 测试与验收计划

| 层次 | 必测场景 | 验证方式 |
| --- | --- | --- |
| Model | 外键级联、object_key 唯一、size 约束、稳定排序和索引 | PostgreSQL Django TestCase |
| 文件校验 | 路径穿越、控制字符、错误扩展/MIME、空文件、超限、非法 UTF-8、非法 JSON、错误二进制签名 | Service 单元测试 |
| Storage | put/open/delete/list 参数、超时、响应关闭、对象不存在幂等 | mock MinIO SDK |
| 创建补偿 | 上传失败无记录、INSERT 失败删除对象、补偿失败可观测、提交后返回 DTO | mock + 数据库断言 |
| Tool 上下文 | 缺少 user/session、跨用户会话、模型不能伪造归属、文本大小限制 | ADK ToolContext 测试替身 |
| 二进制保存 | 生成 Tool 直接传 stream，不经过 Base64 模型参数 | Tool 单元测试 |
| SSE | partial 聚合、多个 Part、白名单、错误 session、重复 artifact_id、普通 FunctionResponse 不误判；tool_call 和落库参数均不含 content/Base64 | 扩展 TurnStreamCollector 测试 |
| SSE 兼容 | 原有 text/thinking/tool_call/tool_response/done/error 字段不回归 | 现有及新增测试 |
| 列表 API | 成功信封、items/total/page/page_size、分页边界、401、跨用户 404 | DRF APIClient |
| 下载 API | 正确文件字节和响应头、HEAD、对象缺失、MinIO 503、跨用户 404、流关闭 | mock 存储 + API 测试 |
| 会话删除 | 提交后投递、任务重复执行、投递失败对账、宽限期内对象不删 | Celery mock + 时间控制 |
| 前端纯函数 | 文件类型、大小格式化、非法 payload、artifact_id 去重 | Vitest |
| 前端状态 | 后台会话事件不串台、旧列表响应不覆盖、新对账失败保留缓存、删除会话清缓存 | Vitest + Vue Test Utils |
| 下载交互 | 非 2xx 不保存、重复点击、Blob URL 释放、loading finally 恢复 | Vitest |
| 前端静态检查 | 类型、构建、中英文 key、暗色和窄屏 | typecheck、build、浏览器验证 |
| 集成 | 真实 MinIO 上传/下载/重启持久化、私有 Bucket、鉴权代理 | 开发 Compose 集成测试 |
| 长连接 | 文件生成超过 60 秒、SSE 中断、客户端 abort、Nginx/uWSGI 超时 | 容器联调 |

后端实施后通过开发 Compose 执行：

```bash
docker compose -f docker-compose.dev.yml run --rm -T backend python manage.py test ai_assistant
docker compose -f docker-compose.dev.yml run --rm -T backend python manage.py check
docker compose -f docker-compose.dev.yml run --rm -T backend python manage.py makemigrations --check
```

前端实施后执行：

```bash
cd frontend
pnpm -F @vben/web typecheck
pnpm exec vitest run web/src/views/ai-assistant
pnpm build:web
```

单元测试不连接真实生产 MinIO；真实对象存储只用于开发 Compose 的隔离 Bucket 集成验证。

## 15. 分阶段实施安排

### 阶段一：基础设施与数据底座

- 增加 MinIO、私有 Bucket、服务账号、持久卷和健康检查。
- 引入 MinIO SDK，编写 Artifact Model、迁移、Storage 和 ArtifactService。
- 完成文件校验、失败补偿和 PostgreSQL 测试。

### 阶段二：ADK 工具与 SSE

- 注入业务会话上下文，注册文本 ArtifactTool。
- 扩展 Collector，保留现有工具事件并新增 artifact_created。
- 完成重复事件、错误事件和当前 ADK 版本契约测试。

### 阶段三：查询、下载与清理

- 增加会话产物列表、Django 鉴权代理下载。
- 接入会话删除后的 Celery 清理和孤立对象对账。
- 完成权限、对象缺失、存储不可用和下载资源关闭测试。

### 阶段四：前端产物区

- 增加 API 类型、面板、按会话缓存、实时合并和历史恢复。
- 接入全局 requestClient 下载、i18n、响应式和错误状态。
- 完成 Vitest、类型检查、构建和浏览器联调。

### 阶段五：二进制产物与发布

- 按实际业务需要逐个增加图片或 ZIP 生成 Tool，内部直接调用 ArtifactService。
- 不为了支持类型而预先引入无调用方的图像/压缩依赖。
- 完成 MinIO 持久化、长连接、灰度、备份监控和回滚演练后发布。

## 16. 方案总结

本方案把产物能力收敛到现有 AI 助手领域：

```text
Agent / 生成 Tool
    ↓
ArtifactService
    ├─ MinIO：文件正文
    └─ PostgreSQL Artifact：业务元数据
    ↓
FunctionResponse(event_type=artifact_created)
    ↓
TurnStreamCollector
    ├─ tool_response：现有 Process Trace
    └─ artifact_created：独立产物区
    ↓
HTTP 列表恢复 + Django 鉴权代理下载
```

最终职责是：**ADK 负责调用，ai_assistant 负责业务管理，MinIO 负责对象存储，PostgreSQL 负责元数据，SSE 负责实时分流，HTTP 负责可靠恢复。**

部署上只需新增 **MinIO 一个长期服务**，以及可选的一次性 Bucket 初始化任务；PostgreSQL、Redis、Celery、Elasticsearch、前端和现有 SSE 服务均复用，不新增第二套基础设施。
