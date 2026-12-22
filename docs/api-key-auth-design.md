# API Key 鉴权设计与实施

| 项目 | 内容 |
|---|---|
| 状态 | Implemented（已实现并通过容器内测试） |
| 所属 App | `accounts`（模型、认证类、加密封装、管理接口） |
| 涉及范围 | 后端新增 API Key 模型与认证类、Key 管理接口、全局认证链配置、依赖与迁移；默认不改前端与既有公开端点 |
| 关联文档 | `docs/system-setting-llm-config-design.md`（Fernet 加密机制来源） |

## 1. 背景与目标

### 现状与问题

- 后端全局 DRF 认证只有 `rest_framework_simplejwt.authentication.JWTAuthentication`，默认权限为 `IsAuthenticated`（`backend/settings.py` 的 `REST_FRAMEWORK`）。
- JWT access token 有效期 2 小时，refresh token 存于 HttpOnly Cookie，不适合 CI、脚本或第三方系统长期机器调用。
- `ai_review` 的 `CodeReviewRunViewSet` 已改为 `permission_classes = [IsAuthenticated]`，创建/查询评审需 JWT 或 `Authorization: Api-Key <key>`。
- `djangorestframework-api-key` 3.x（当前最新 3.1.0）已移除 2.x 的 `APIKeyAuthentication` 认证类，仅提供 `AbstractAPIKey` 模型基类、`KeyParser` 与 `HasAPIKey` 权限类；其内置 `APIKey` 模型不绑定 `User`，且只存哈希不存明文。

### 本期目标

- 引入 `djangorestframework-api-key==3.1.0`，在其模型基类之上扩展绑定 `User` 的 API Key 模型。
- 自研 DRF 认证类（继承 `BaseAuthentication`），解析请求中的 API Key，校验通过后把绑定用户解析并赋给 `request.user`。
- 使用现有 `SYSTEM_SETTING_ENCRYPTION_KEY`（Fernet）对明文 Key 加密后落库，支持按需取回明文。
- 提供 JWT 登录用户可用的 Key 管理接口：普通用户可自助申请、查看列表/明文、启停（可逆开关）与续签本人名下的 Key；超管保留管理全部用户 Key 的能力。
- 在个人中心左侧菜单「修改密码」正下方提供「API Key」自助管理 Tab（见第 11 节）。
- API Key 与现有 JWT 登录并存、互不影响；暂不做 scope / 权限范围细分。

### 非目标

- 不做 Key 的 scope / 细粒度权限范围控制。
- 不做 Key 的单向 `revoke` 吊销业务流程（继承列固定 `False` 不使用）。
- `ai_review` 的 `CodeReviewRunViewSet` 已在后续变更中收紧为 `IsAuthenticated`（支持 JWT 与 API Key，见第 7 节说明）。
- 不改动 `skill_hub` 下载与 `.well-known/skills/*` 等公开端点。

### 验收标准

- 携带有效 API Key（`Authorization: Api-Key <key>`）请求受保护接口（如 `/api/auth/me`），返回 200 且 `request.user` 为 Key 绑定的 `User`。
- 携带无效、被手动停用（Key `is_active=False`）、已过期或绑定用户已停用（User `is_active=False`）的 Key，返回 401 英文错误信息；停用的 Key 重新启用后原 Key 立即恢复可用。
- 不携带 Key 但携带有效 JWT 的请求仍按原 JWT 认证通过；两者都不带的请求按默认权限返回 401/403。
- 数据库表中不存在明文 Key：`hashed_key` 为库生成的 SHA-512 哈希，`key_ciphertext` 为 Fernet 密文；密文可经 `decrypt_api_key` 还原为原始明文。
- 用 API Key 无法调用 Key 管理接口（管理接口仅接受 JWT）；普通用户只能访问和修改本人名下 Key（跨用户返回 404 或 400），超管可跨用户管理。

## 2. 现状与总体方案

### 现有实现（复用项）

- JWT 认证：`rest_framework_simplejwt` 已在 `REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']` 与 `SIMPLE_JWT` 配置（`AUTH_HEADER_TYPES = ('Bearer',)`）。
- 统一响应：`backend/api.py` 的 `ApiResponseMixin` 与 `ok()`，成功响应包装为 `{"code": 0, "data": ..., "message": "OK"}`。
- 超管权限：`system_setting/permissions.py` 的 `IsSuperuser`（检查 `request.user.is_authenticated and request.user.is_superuser`）。
- Fernet 加解密：`system_setting/crypto.py` 的 `encrypt_api_key(text) -> (ciphertext, version)` 与 `decrypt_api_key(ciphertext) -> text`，密钥取自环境变量 `SYSTEM_SETTING_ENCRYPTION_KEY` 或 `settings.SYSTEM_SETTING_ENCRYPTION_KEY`，版本取自 `SYSTEM_SETTING_ENCRYPTION_KEY_VERSION`（默认 `v1`）。加密失败抛 `APIKeyEncryptionError`。
- 用户模型：`accounts.User`（`settings.AUTH_USER_MODEL`），含 `is_active` 字段。

### App 与依赖边界

- 扩展 `accounts` App：API Key 属于用户账号凭证，不新建独立 App。
- 跨 App 调用方向：`accounts` → `system_setting.crypto`（仅 import 模块级加解密函数）。`system_setting` 不反向依赖 `accounts` 的模型、序列化器或视图，无循环依赖。
- 第三方库：`rest_framework_api_key` 仅提供抽象模型、`KeyGenerator`、`KeyParser` 与权限工具；业务模型与认证逻辑自包含在 `accounts`。

### 业务流程

**签发 Key（JWT：超管代签或登录用户自助）：**
1. 调用方携带 JWT 调用 `POST /api/auth/api-keys`：超管提交目标 `user_id`（必填）、`name`、可选 `expiry_date`；普通用户提交 `name`、可选 `expiry_date`（`user_id` 可省略，省略即绑定本人，传非本人 ID 返回 400）。
2. 校验目标用户存在且有效；调用 `UserApiKey.objects.assign_key(obj)`（库方法，只生成明文 Key 并填充 `id`/`prefix`/`hashed_key`，**不落库**）。
3. 在 `transaction.atomic()` 内调用 `ciphertext, _ = encrypt_api_key(明文)` 取密文赋给 `obj.key_ciphertext`（忽略返回的版本号，不单独存版本列），后执行一次 `obj.save()`，明文与密文不经过第二次 UPDATE。
4. 响应返回明文 Key（仅本次响应展示明文），落库的只有哈希与密文。

**API Key 请求认证：**
1. DRF 依次执行 `DEFAULT_AUTHENTICATION_CLASSES`：先 `JWTAuthentication`，后 `UserApiKeyAuthentication`。
2. `UserApiKeyAuthentication` 使用库自带的 `KeyParser().get(request)` 解析 Key（默认识别 `Authorization: Api-Key <key>`；`Bearer` 前缀会被解析器忽略并返回 `None`）。
3. 未携带 Key → 返回 `None`，按匿名或前序 JWT 结果继续走权限检查。
4. 携带 Key → 按 `prefix` 查出 Key 记录并用 SHA-512 校验 `hashed_key`：
   - 查不到 / 哈希不符 → 抛 `AuthenticationFailed('Invalid API key.')`（401）。
   - Key 自身 `is_active=False` → 抛 `AuthenticationFailed('API key is disabled.')`（401）。
   - `has_expired` 为真 → 抛 `AuthenticationFailed('API key has expired.')`（401）。
   - 绑定用户 `is_active=False` → 抛 `AuthenticationFailed('User account is disabled.')`（401）。
5. 全部通过 → 返回 `(api_key.user, api_key)`，DRF 自动设置 `request.user = api_key.user`、`request.auth = api_key`，后续 `IsAuthenticated` 与业务逻辑正常执行。

**启停 Key（可逆开关）：**
- 超管调用启停接口把 Key 自身的 `is_active` 置为 `False`（停用）或 `True`（重新启用），幂等生效。停用立即阻断认证，启用后原 Key 字符串立即恢复可用；手动启停只改 `is_active`，不影响 `expiry_date`。

**续签 Key：**
- 超管调用续签接口更新 `expiry_date` 为未来的时间（已过期但未手动停用的 Key 续签后即可恢复可用）。续签只改 `expiry_date`，不改变 `is_active` 开关状态。

### 技术选型

- 模型：继承 `rest_framework_api_key.models.AbstractAPIKey`（方式 A，单表）。不采用「内置 `APIKey` + OneToOne 扩展表」双表方案，避免跨表同步状态与额外 JOIN。继承的 `revoked` 列保留在表中并固定为默认 `False`（不使用库的单向吊销语义），业务启停只用自增的 `is_active` 字段。
- 认证：继承 DRF `rest_framework.authentication.BaseAuthentication` 自研认证类（因库 3.1.0 无认证类可继承）。相比在 `HasAPIKey` 权限类里手动改 `request.user`，不存在权限列表顺序敏感、`request.auth` 未设置的问题。
- 请求头解析：直接复用库 `KeyParser`，因此未来如需改为自定义 `X-API-Key` 头，只需在 settings 配置 `API_KEY_CUSTOM_HEADER = 'HTTP_X_API_KEY'`（注意必须是 Django `request.META` 键名，大写并带 `HTTP_` 前缀），无需修改代码。本期默认不配置该项，即使用 `Authorization: Api-Key <key>`。

## 3. 数据库设计

### 3.1 表清单与关系

| Model | 数据库表 | 所属 App | 用途 | 上游/下游关系 |
|---|---|---|---|---|
| `UserApiKey`（继承 `AbstractAPIKey`） | `accounts_userapikey` | `accounts` | 存储用户 API Key 哈希、密文、归属用户与启停/过期状态 | FK → `accounts_user`（`on_delete=CASCADE`） |
| `APIKey`（库内置具体模型，自动建表） | `rest_framework_api_key_apikey` | `rest_framework_api_key` | 库默认表，本方案业务**不使用、保持空表** | 无外键关系 |

> 说明：只要 `rest_framework_api_key` 在 `INSTALLED_APPS` 中，其自带迁移就会创建内置 `apikey` 表；业务代码与权限类均指向 `UserApiKey`，不使用该空表。

### 3.2 字段设计：`accounts_userapikey`

继承自 `AbstractAPIKey` 的字段：

| 字段 | Django/PostgreSQL 类型 | null / blank | 默认值 | 含义与校验 |
|---|---|---|---|---|
| `id` | `CharField(150)` / varchar(150) | 否 / 否 | `assign_key` 生成 | 主键，值为 `prefix.sha512$$<hex>`（约 146 字符），**不对外暴露于 URL 或接口响应** |
| `prefix` | `CharField(8)` / varchar(8) | 否 / 否 | `assign_key` 生成 | 唯一前缀，用于 `get_from_key` 快速定位记录与对外资源标识 |
| `hashed_key` | `CharField(150)` / varchar(150) | 否 / 否 | `assign_key` 生成 | 明文 Key 的 SHA-512 哈希，仅供库 `is_valid` 校验 |
| `created` | `DateTimeField` / timestamptz | 否 / 否 | `auto_now_add=True` | 创建时间，带 `db_index=True`（基类定义） |
| `name` | `CharField(50)` / varchar(50) | 否 / 否 | 必填（无默认，基类 `default=None`） | Key 用途名称，最长 50 字符，不要求唯一 |
| `revoked` | `BooleanField` / boolean | 否 / 否 | `False` | 基类自带列；本方案不使用吊销语义，始终保持默认 `False`，也不暴露在 API 响应中 |
| `expiry_date` | `DateTimeField` / timestamptz | 是 / 是 | `None` | 过期时间，`null` 表示永不过期 |

新增字段：

| 字段 | Django/PostgreSQL 类型 | null / blank | 默认值 | 含义与校验 |
|---|---|---|---|---|
| `user` | `ForeignKey(settings.AUTH_USER_MODEL)` / bigint | 否 / 否 | 无 | 绑定用户，`on_delete=models.CASCADE`，`related_name='user_api_keys'`；用户删除时其 Key 一并删除 |
| `key_ciphertext` | `TextField` / text | 否 / 否 | 无 | 明文 Key 经 `encrypt_api_key` 加密后的 Fernet 密文（base64 文本）；不单独存 `key_version` 版本列（解密接口只按当前密钥解，不需要版本元数据） |
| `is_active` | `BooleanField` / boolean | 否 / 否 | `True` | Key 自身的启用开关：`False` 停用（认证 401），可随时改回 `True` 恢复使用 |

自定义 `Meta`：
- `ordering = ['-created']`（保持基类行为）
- `verbose_name = 'User API key'`、`verbose_name_plural = 'User API keys'`

### 3.3 关系、约束与索引

| 类型 | 定义 | 业务原因 | 并发/查询依据 |
|---|---|---|---|
| PrimaryKey | `id`（基类 `CharField(150), unique=True, primary_key=True`） | 库 `assign_key` 生成规则要求 | 主键唯一 |
| UniqueConstraint | `prefix`（基类 `unique=True`） | 前缀需唯一定位候选 Key（`get_from_key` 用 `queryset.get(prefix=prefix)`，重名会抛 `MultipleObjectsReturned`） | `prefix` 为 8 位随机字符（字母数字，约 62^8 空间），生成冲突概率极低；若并发碰撞触发 `IntegrityError` 由事务回滚并返回 500（极低频可重试） |
| ForeignKey | `user` → `accounts_user.id`, `CASCADE` | 绑定用户生命周期；用户注销后 Key 自动失效 | `ON DELETE CASCADE` 由数据库保证，无需代码清理 |
| Index | `(user, is_active)`（`models.Index(fields=['user', 'is_active'])`） | 管理列表按 `user_id` 过滤并区分启停状态 | 匹配列表查询条件 |

> 不添加明文唯一约束（密文每次随机 IV 不同不可做唯一索引）；同一明文重复生成概率可忽略。

### 3.4 数据生命周期

- 创建：仅通过 `accounts` 的 Key 管理接口创建；同一用户可持有多把 Key（不同 `name`）。
- 启停：`is_active=False` 停用后认证立即拒绝，记录保留，超管可随时通过启停接口恢复为 `is_active=True`。
- 过期：`expiry_date` 到期即不可用，记录保留，可通过续签接口延长 `expiry_date` 恢复（不影响 `is_active`）。
- 删除：Key 记录本身不提供物理删除接口；绑定 `User` 被删除时由数据库级联删除其全部 Key。
- 无历史数据回填、无 PostgreSQL 扩展依赖。

## 4. 接口与数据契约

### 4.1 接口清单及表关系

管理接口统一规则：
- 显式声明 `authentication_classes = [JWTAuthentication]`（固定 JWT，不允许用 API Key 调用管理接口）。
- `permission_classes = [IsAuthenticated]`（任何 JWT 登录用户可调；超管跨用户管理，普通用户仅能管理绑定自身的 Key）。
- 数据隔离规则：普通用户的 `get_queryset()` 强制追加 `.filter(user=request.user)`，因此对他人 `prefix` 执行详情、`reveal`、`status`、`renew` 一律返回 404（不泄露资源存在性）；超管不过滤用户，支持 `?user_id=` 过滤全量数据。
- 继承 `ApiResponseMixin` 保证成功响应包装为 `{"code": 0, "data": ..., "message": "OK"}`。
- 资源路径标识使用 `prefix`（8 位安全字符串），不使用包含哈希值的主键 `id`。

| 方法 | 路径 | 用途 | 认证/权限 | 涉及表与操作 | 成功状态码 |
|---|---|---|---|---|---|
| `POST` | `/api/auth/api-keys` | 签发 Key（超管指定 `user_id`；普通用户默认/仅能为本人） | JWT 登录（本人或超管） | `accounts_userapikey` / INSERT | 201 |
| `GET` | `/api/auth/api-keys` | Key 列表（超管可按用户过滤；普通用户仅本人） | JWT 登录（本人或超管） | `accounts_userapikey` / SELECT | 200 |
| `GET` | `/api/auth/api-keys/{prefix}` | Key 详情（不含明文/密文） | JWT 登录（本人或超管） | `accounts_userapikey` / SELECT | 200 |
| `GET` | `/api/auth/api-keys/{prefix}/reveal` | 读取解密后的明文 Key | JWT 登录（本人或超管） | `accounts_userapikey` / SELECT（应用层解密） | 200 |
| `POST` | `/api/auth/api-keys/{prefix}/status` | 启用/停用 Key（可逆，幂等） | JWT 登录（本人或超管） | `accounts_userapikey` / UPDATE `is_active` | 200 |
| `POST` | `/api/auth/api-keys/{prefix}/renew` | 续签 Key（更新过期时间） | JWT 登录（本人或超管） | `accounts_userapikey` / UPDATE `expiry_date` | 200 |

受影响既有接口鉴权变化：

- 全局 `DEFAULT_AUTHENTICATION_CLASSES` 追加 `UserApiKeyAuthentication` 后，所有原本走默认 `authentication_classes` 且权限为 `IsAuthenticated` 或 `IsSuperuser` 的接口，自动支持「有效 JWT」或「绑定对应用户的有效 API Key」二选一。
- 若 API Key 绑定的用户不是超管，仍无法访问 `IsSuperuser` 接口（如 `system_setting`），符合预期权限边界。
- 显式声明了 `permission_classes = [AllowAny]` 的接口（如 `skill_hub` 下载/发现）保持原样；`ai_review` 的 `CodeReviewRunViewSet` 后续已改为 `IsAuthenticated`。
- `accounts` 的 login/refresh/logout 已显式 `authentication_classes = []`，不受全局新增认证类影响。

### 4.2 接口明细

#### 4.2.1 `POST /api/auth/api-keys`

请求 JSON：

| 字段 | 类型 | 必填 | 校验 |
|---|---|---|---|
| `user_id` | int | 条件必填 | 超管必填且用户必须存在；普通用户可不传（默认绑定本人），若传必须等于本人 `user.id`，否则返回 400（`You can only create API keys for yourself.`） |
| `name` | str | 是 | 非空白，1–50 字符 |
| `expiry_date` | datetime ISO8601 字符串 | 否 | 若传值必须晚于当前时间；不传为 `null`（永不过期） |

成功响应（201）`data`：

```json
{
  "prefix": "a1b2c3d4",
  "name": "ci-backend",
  "user_id": 3,
  "username": "ci-bot",
  "is_active": true,
  "expiry_date": null,
  "created": "2026-12-22T10:00:00Z",
  "is_usable": true,
  "api_key": "a1b2c3d4.<32位随机明文>"
}
```

说明：`api_key` 明文仅在本接口返回；同时落库的 `key_ciphertext` 支持后续解密（见 `reveal`）。事务内一次 `save()` 完成落库，无任务投递、无外部副作用。

#### 4.2.2 `GET /api/auth/api-keys`

查询参数：`user_id`（可选，正整数；非正整数或非法值返回 400）。

成功响应（200）`data`：对象数组（当前无分页配置，数量级为后台管理小规模数据；按 `-created` 排序）：

```json
[
  {
    "prefix": "a1b2c3d4",
    "name": "ci-backend",
    "user_id": 3,
    "username": "ci-bot",
    "is_active": true,
    "expiry_date": null,
    "created": "2026-12-22T10:00:00Z",
    "is_usable": true
  }
]
```

`is_usable` 为计算字段：`obj.is_active and not obj.has_expired and obj.user.is_active`。列表与详情均不返回 `id`、`hashed_key`、`key_ciphertext` 或 `revoked`。

#### 4.2.3 `GET /api/auth/api-keys/{prefix}`

- 返回字段同 4.2.2 单条结构。
- `prefix` 不存在返回 404。

#### 4.2.4 `GET /api/auth/api-keys/{prefix}/reveal`

- 返回 `data`：`{"prefix": "a1b2c3d4", "api_key": "<解密后的明文>"}`。
- 解密失败（如密钥被轮换且未做 MultiFernet 兼容）返回 500 英文错误并记录脱敏日志，不回退输出密文。

#### 4.2.5 `POST /api/auth/api-keys/{prefix}/status`

- 用途：启用或停用指定 Key（可逆开关，替代库的单向吊销）。
- 请求体：`{"is_active": false}`（必填布尔值 `true` / `false`，不接受缺省或 `null`）。
- 幂等行为：重复传入相同状态直接返回 200 与当前详情，不报错。
- 停用（`is_active: false`）后该 Key 立即无法通过认证（401 `API key is disabled.`）；重新启用（`is_active: true`）后原 Key 字符串立即恢复可用（前提：未过期且绑定用户启用）。
- 成功返回 200 与 4.2.2 单条结构；只更新 `is_active` 单列，不改变 `expiry_date` 或其他字段。

#### 4.2.6 `POST /api/auth/api-keys/{prefix}/renew`

- 用途：为指定 Key 续签（延长或重新设置过期时间），已过期且未手动停用的 Key 可通过续签恢复可用。
- 请求体：`{"expiry_date": "2027-12-22T12:00:00Z"}`（必填 ISO 8601 时间，不允许为 `null`；必须晚于当前时间 `timezone.now()`，否则返回 400）。
- 规则：
  - `prefix` 不存在返回 404 `API key not found.`。
  - 更新 `expiry_date` 后返回 200 与 4.2.2 单条结构；若 Key `is_active=True`、绑定用户 `is_active=True` 且新过期时间在未来，续签后 `is_usable` 立即为 `true`。
  - 续签**只改 `expiry_date`**：不改变手动启停开关 `is_active`（若 Key 被手动停用，续期后仍是停用状态，需调 `/status` 重新开启），也不改变明文 Key 本身（`prefix`、`id`、`hashed_key`、`key_ciphertext` 均不变），调用方已保存的原 Key 字符串继续可用；响应中不返回明文。
- 并发一致性：使用 `UserApiKey.objects.filter(pk=obj.pk).update(expiry_date=new_expiry)` 或 `obj.save(update_fields=['expiry_date'])` 只更新 `expiry_date` 单列，避免覆盖并发的启停状态修改。

### 4.3 状态与错误契约

所有错误消息为英文；业务管理接口通过 DRF 异常抛出，响应经 DRF 默认异常结构（`{"detail": "..."}`，非 2xx 不被 `ApiResponseMixin` 包装）。

| 场景 | HTTP 状态码 | 稳定错误码 / code | 英文消息 | 客户端行为 |
|---|---|---|---|---|
| 管理接口未带凭证 / API Key 调管理接口 / Key 无效 | 401 | `not_authenticated` / `authentication_failed` | `Authentication credentials were not provided.` / `Invalid API key.` | 检查凭证，使用 JWT 重新登录或更换 Key |
| 普通用户跨用户创建（传他人 `user_id`） | 400 | `validation_error` | `You can only create API keys for yourself.` | 省略 `user_id` 或传本人 ID |
| 普通用户操作他人 Key（详情/reveal/status/renew） | 404 | `not_found` | `API key not found.` | 核对 prefix（不泄露资源存在性） |
| Key 被手动停用 | 401 | `authentication_failed` | `API key is disabled.` | 联系超管在启停接口重新开启 |
| Key 过期 | 401 | `authentication_failed` | `API key has expired.` | 联系超管续签或重新签发 Key |
| 绑定用户已停用 | 401 | `authentication_failed` | `User account is disabled.` | 启用用户或换绑 |
| Key 记录不存在 | 404 | `not_found` | `API key not found.` | 核对 prefix |
| 请求字段非法（如 user_id 不存在、name 超长） | 400 | `validation_error` | 具体英文校验消息（如 `User does not exist.`） | 修正入参 |
| 启停接口重复设置相同状态 | 200 | 正常 `code: 0` | `OK` | 幂等，无需处理 |
| 启停接口 `is_active` 缺失或非布尔值 | 400 | `validation_error` | 字段级英文校验消息（置于 `is_active` 下） | 传入 `true` 或 `false` |
| 续签入参 `expiry_date` 缺失/为空/非未来时间 | 400 | `validation_error` | `Expiry date must be in the future.`（字段级错误置于 `expiry_date` 下） | 传入未来的有效过期时间 |

## 5. 详细实现方案

### 5.1 Model 与迁移（`accounts/models.py`）

- `class UserApiKey(AbstractAPIKey)`：增加 `user`、`key_ciphertext`、`is_active`（`BooleanField(default=True)`）字段与 `(user, is_active)` 索引，自定义 `Meta.verbose_name`；继承的 `revoked` 列保持默认 `False` 不使用。
- 模型覆写 `__str__`：直接沿用基类返回 `self.name`，不包含 `id` 或 `hashed_key`。
- 不在 Django `admin.py` 注册 `UserApiKey`（避免绕过业务接口直接生成没有 `key_ciphertext` 的 Key）。
- 迁移由容器内 `python manage.py makemigrations accounts` 生成，不手工编写迁移文件。

### 5.2 加密封装与业务服务（`accounts/api_key_services.py`）

为隔离 `system_setting.crypto` 抛出的异常类型并做事务编排，新增薄服务模块（`accounts` 内部使用）：

- `create_user_api_key(*, user, name, expiry_date=None) -> tuple[UserApiKey, str]`：
  1. 构造 `obj = UserApiKey(user=user, name=name, expiry_date=expiry_date)`。
  2. `plaintext = UserApiKey.objects.assign_key(obj)`（库 public 方法，仅填充 `id`/`prefix`/`hashed_key` 并返回明文，不写库）。
  3. `ciphertext, _ = encrypt_api_key(plaintext)`，赋给 `obj.key_ciphertext`（版本号返回值忽略，不落库）。
  4. 外层 `transaction.atomic()` 包裹 `obj.save()`，一次 INSERT 落库；捕获 `IntegrityError` 转 `ValidationError('API key collision, please retry.')` 并使用 `raise ... from exc`。
  5. 返回 `(obj, plaintext)`。
- `decrypt_user_api_key(api_key_obj: UserApiKey) -> str`：调用 `decrypt_api_key(api_key_obj.key_ciphertext)`。
- 异常处理：捕获 `system_setting.crypto.APIKeyEncryptionError`，向上抛为 DRF `APIException`（HTTP 500；加密失败 `detail='API key encryption is unavailable.'`，解密失败 `detail='API key decryption is unavailable.'`），不泄露密钥配置细节。

### 5.3 认证类（`accounts/authentication.py`）

- `class UserApiKeyAuthentication(BaseAuthentication)`：
  - 复用模块级 `KeyParser()` 实例解析请求头（自动跟随 `API_KEY_CUSTOM_HEADER` 配置）。
  - `authenticate(self, request)`：取不到 Key 返回 `None`；取到则按 `prefix` 查出记录并用 `is_valid(raw_key)` 校验哈希（失败抛 `AuthenticationFailed('Invalid API key.')`）；依次检查 `api_key.is_active`（False 抛 `AuthenticationFailed('API key is disabled.')`）、`has_expired`（True 抛 `AuthenticationFailed('API key has expired.')`）与 `api_key.user.is_active`（False 抛 `AuthenticationFailed('User account is disabled.')`）；通过返回 `(api_key.user, api_key)`。
  - 查询时使用 `UserApiKey.objects.select_related('user')` 不可用（`get_from_key` 内部用 `get_usable_keys()`，即 `filter(revoked=False)`）：为避免多一次查询，认证类直接 `UserApiKey.objects.get_usable_keys().select_related('user').filter(prefix=prefix).first()` 后调用 `api_key.is_valid(raw_key)`（库的公开模型方法，内部做 SHA-512 常量时间校验与哈希器升级），再判断 `has_expired`。逻辑与 `get_from_key` 一致但附带 `select_related('user')`，每次认证仅需 1 条 SQL。
  - 不覆写 `authenticate_header`（返回 `None`）：401 响应的 `WWW-Authenticate` 由链中首个认证类（`JWTAuthentication`，`Bearer`）提供，保持现状。

### 5.4 Serializer（`accounts/serializers.py` 新建）

- `UserApiKeyCreateSerializer`：`user_id`（`IntegerField(min_value=1)`）、`name`（`CharField(max_length=50, trim_whitespace=True, allow_blank=False)`）、`expiry_date`（`DateTimeField(required=False, allow_null=True)`）；`validate` 校验 `expiry_date > timezone.now()`；在视图或服务层校验 `user_id` 对应用户存在（不存在抛 DRF `ValidationError({'user_id': ['User does not exist.']})`）。
- `UserApiKeyStatusSerializer`：`is_active`（`BooleanField(required=True)`，不接受 `null`）。
- `UserApiKeyRenewSerializer`：`expiry_date`（`DateTimeField(required=True, allow_null=False)`），`validate_expiry_date` 校验必须晚于 `timezone.now()`，否则抛 `ValidationError('Expiry date must be in the future.')`。
- `UserApiKeySerializer`（只读输出）：输出 `prefix/name/user_id/username/is_active/expiry_date/created/is_usable`；`username` 通过 `source='user.username'` 读取，`is_usable` 用 `SerializerMethodField` 计算 `obj.is_active and not obj.has_expired and obj.user.is_active`。**不输出 `revoked`、`id`、`hashed_key`、`key_ciphertext`**。
- 明文输出不走 ModelSerializer 持久字段，由视图在创建响应 `data` 中显式组装 `api_key` 键；`reveal` 响应同理显式组装；启停与续签响应只走 `UserApiKeySerializer`，不附加明文。

### 5.5 View 与 URL

- 基于 **`ModelViewSet`** 实现：在 `accounts/views.py` 新增 `UserApiKeyViewSet(ApiResponseMixin, viewsets.ModelViewSet)`，类上统一声明 `authentication_classes = [JWTAuthentication]`、`permission_classes = [IsAuthenticated]`、`lookup_field = 'prefix'`（不用主键 `id` 做 URL 定位）。继承 `ApiResponseMixin` 保证所有 2xx 响应被自动包装为 `{"code": 0, "data": ..., "message": "OK"}`。
- `get_queryset()` 基础查询为 `UserApiKey.objects.select_related('user').order_by('-created')`：非超管先强制 `.filter(user=request.user)`；再处理可选 `?user_id=` 过滤（非法值抛 400，普通用户传他人 `user_id` 与本人过滤条件叠加后返回空列表）。覆写 `get_object()` 在查不到时抛 `NotFound('API key not found.')`（404）。
- `get_serializer_class()` 按 `self.action` 切换 Serializer：`create` → `UserApiKeyCreateSerializer`，`status` → `UserApiKeyStatusSerializer`，`renew` → `UserApiKeyRenewSerializer`，其余（`list`/`retrieve`/`reveal`）→ `UserApiKeySerializer`（`reveal` 仅借用对象，不序列化密文）。
- **不通过 `DefaultRouter` 全量注册**，而是在 `accounts/urls.py` 用显式 `.as_view({...})` 动作映射只暴露需要的 6 个端点（共 5 条 `path`，因为 `GET` 列表与 `POST` 创建共用 `/api/auth/api-keys` 这一条 `path`；未映射的 `PUT`/`PATCH`/`DELETE` 由 `ViewSetMixin.as_view` 自动绑定为 `http_method_not_allowed` 返回 405，杜绝误开修改/物理删除路由）：

```python
path('auth/api-keys', UserApiKeyViewSet.as_view({'get': 'list', 'post': 'create'}), name='api-key-list-create'),
path('auth/api-keys/<str:prefix>', UserApiKeyViewSet.as_view({'get': 'retrieve'}), name='api-key-detail'),
path('auth/api-keys/<str:prefix>/reveal', UserApiKeyViewSet.as_view({'get': 'reveal'}), name='api-key-reveal'),
path('auth/api-keys/<str:prefix>/status', UserApiKeyViewSet.as_view({'post': 'status'}), name='api-key-status'),
path('auth/api-keys/<str:prefix>/renew', UserApiKeyViewSet.as_view({'post': 'renew'}), name='api-key-renew'),
```

- `create`：用 `UserApiKeyCreateSerializer` 校验入参；超管要求 `user_id` 必填且用户存在，普通用户忽略/拒绝非本人 `user_id` 并将目标用户固定为 `request.user`；随后调服务层 `create_user_api_key(...)` 拿 `(obj, plaintext)`，响应 `data` 为 `UserApiKeySerializer(obj)` 的结果追加 `api_key=plaintext`，返回 **HTTP 201**。
- `retrieve`：复用 `ModelViewSet.retrieve` 返回单条详情（不含明文）。
- `reveal`（普通方法，返回 `ok({'prefix': obj.prefix, 'api_key': decrypt_user_api_key(obj)})`）：解密失败由服务层转英文 500。
- `status`：用 `UserApiKeyStatusSerializer` 校验入参，`obj.is_active = value` 后 `obj.save(update_fields=['is_active'])` 只更新该列，记录 `logger.info('user_api_key_status_changed', ...)`，返回 200 及 `UserApiKeySerializer` 最新详情（返回 `ok(...)` 避免二次包装）。
- `renew`：用 `UserApiKeyRenewSerializer` 校验入参，`obj.expiry_date = new_expiry` 后 `obj.save(update_fields=['expiry_date'])` 只改单列（不改 `is_active` 与明文），记录 `logger.info('user_api_key_renewed', key_prefix=obj.prefix, user_id=obj.user_id)`，返回 200 及最新详情。

> 注意：`<str:prefix>` 不匹配 `/`，不会吞掉 `reveal`/`status`/`renew` 子路径。

### 5.6 Celery / 外部系统

无新增 Celery 任务、队列或定时任务；不调用外部系统。

### 5.7 异常与日志

- 使用 `structlog.get_logger(__name__)` 输出英文事件名日志（`snake_case`）：
  - 签发成功：`logger.info('user_api_key_created', key_prefix=obj.prefix, user_id=user.id)`（INFO）。
  - 启停成功：`logger.info('user_api_key_status_changed', key_prefix=obj.prefix, user_id=obj.user_id, is_active=obj.is_active)`（INFO）。
  - 认证失败：返回 401 属于预期 4xx，记 `logger.warning('user_api_key_auth_failed', reason='invalid_or_expired', prefix=prefix[:8])`（WARNING 或不记日志，禁止 ERROR 刷屏），**绝不记录 `raw_key`、`request.headers` 或 `request.META`**。
  - 加密失败：记 `logger.error('user_api_key_crypto_failed', operation='encrypt_or_decrypt', key_prefix=obj.prefix)`（ERROR，不打印密钥/明文/密文）。
- 主动异常消息、`default_detail` 全部使用英文；docstring 与说明性注释用中文。

### 5.8 配置与部署

- `backend/requirements.txt`：新增 `djangorestframework-api-key==3.1.0`。
- `backend/backend/settings.py`：
  - `INSTALLED_APPS` 第三方应用段新增 `'rest_framework_api_key'`。
  - `REST_FRAMEWORK['DEFAULT_AUTHENTICATION_CLASSES']` 改为：

    ```python
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'accounts.authentication.UserApiKeyAuthentication',
    ),
    ```
  - 默认**不设置** `API_KEY_CUSTOM_HEADER`（使用 `Authorization: Api-Key <key>`）；如后续决定用 `X-API-Key`，配置 `API_KEY_CUSTOM_HEADER = 'HTTP_X_API_KEY'` 并在 settings 中说明。浏览器跨域带 `X-API-Key` 时才需追加 `CORS_ALLOW_HEADERS`（默认 `Authorization` 已在 CORS 默认允许头中，无需改 CORS）。
  - 复用现有 `SYSTEM_SETTING_ENCRYPTION_KEY`，**不新增加密密钥配置项**。注意 `.env` 与 settings 现有值保持一致；若生产环境通过环境变量覆盖了 `SYSTEM_SETTING_ENCRYPTION_KEY`，以环境变量为准，且**轮换该密钥会导致旧 `key_ciphertext` 无法解密**（不影响库用 `hashed_key` 做的日常 Key 认证，仅影响 `reveal` 解密功能）。
- 运行容器内依赖：当前开发/Worker 容器镜像尚未安装 `djangorestframework-api-key`。开发联调前需确认采用「容器内临时 `pip install` 验证」还是「重新构建后端镜像并重建容器」（镜像/环境变更需用户批准后执行）。
- Compose、Makefile、uWSGI 配置：无需修改。

## 6. 新增依赖与基础设施

| 类型 | 名称与版本约束 | 用途 | 引入理由 | 已评估替代方案 | 配置与运维成本 |
|---|---|---|---|---|---|
| Python 库 | `djangorestframework-api-key==3.1.0`（依赖仅 `packaging`） | Key 生成、SHA-512 哈希校验、`prefix` 解析、`AbstractAPIKey` 基类与 `KeyParser` | 用户指定使用该库；避免自写哈希与密钥生成逻辑 | 纯自研 `secrets` + `hashlib.sha256`（用户未选） | 需在镜像中安装；官方 classifiers 声明支持到 Django 5.2 / Python 3.13，本项目 Django 6.1 / Python 3.13 需实测 `check` 与测试验证 |

- PostgreSQL 扩展：无新增。
- 基础设施：无新增（不引入 Redis Key 缓存；每次认证一次 PostgreSQL 查询）。

## 7. 迁移、发布与回滚

### 迁移与发布顺序

1. 容器内安装依赖并确认 `python manage.py check` 通过（在 Django 6.1 下验证第三方库无兼容性报错）。
2. 容器内执行 `python manage.py makemigrations accounts` 生成 `UserApiKey` 迁移，人工检查迁移内容（只新增 `accounts_userapikey` 表，不动既有表）。
3. 执行 `python manage.py migrate`：同时会应用 `rest_framework_api_key` 自带的建表迁移（创建内置空表 `rest_framework_api_key_apikey`）和 `accounts` 的新表迁移。注意先确认迁移不会连带执行其他 App 未应用的积压迁移（先 `python manage.py showmigrations` 核对）。
4. 重启后端进程使 settings 生效（开发环境 `runserver` 会自动重载代码，但新装依赖后建议确认重载成功）。
5. 验证：`GET /api/auth/me` 分别用 JWT 和 `Authorization: Api-Key <key>` 测试返回 200 且为对应用户。

### `ai_review` 接口收紧状态（已实施）

`CodeReviewRunViewSet` 已从 `AllowAny` 改为 `IsAuthenticated`（沿用全局认证链 JWT + `UserApiKeyAuthentication`）。前端页面 `requestClient` 自带 JWT 不受影响；CI/脚本需携带 `Authorization: Api-Key <key>`，匿名访问返回 401。

### 回滚

- 代码回滚：移除 settings 中 `UserApiKeyAuthentication` 与 `rest_framework_api_key` 后重启即恢复原 JWT 行为。
- 数据库回滚：新增表无外键被其他业务表引用（只有指向 `accounts_user` 的外键），回滚代码后可执行反向迁移删除 `accounts_userapikey`；`rest_framework_api_key` 空表可按库迁移回退（无业务数据）。禁止修改已共享迁移文件。
- 兼容性：上线本方案不强制既有 JWT 请求改变调用方式，无需灰度双写。

## 8. 安全与一致性

- 防自举：Key 管理接口硬编码 `authentication_classes = [JWTAuthentication]` + `permission_classes = [IsAuthenticated]`，持有普通用户 API Key 无法签发、启停或续签 Key，即使 Key 绑定的用户是超管也不行（强制 JWT 管理凭证）。
- 对象级数据隔离：普通用户的 queryset 强制 `filter(user=request.user)`，他人 Key 详情/动作统一 404；创建时普通用户目标用户固定为 `request.user`，传他人 `user_id` 返回 400。
- 最小权限：给 CI 签 Key 时建议绑定普通权限用户（如专用 `ci-bot`），避免绑定超管导致 Key 可调 `IsSuperuser` 接口。
- 明文保护：明文只在创建响应与（可选的）`reveal` 响应中出现；`hashed_key` 与 `key_ciphertext` 从不出现在 API 响应和日志中；URL 使用 8 位 `prefix` 而非含哈希的主键 `id`。
- 停用传播：认证类每次实时校验 Key 的 `is_active`、`has_expired` 与 `api_key.user.is_active`，停用 Key、停用用户或过期立即生效（无缓存）。
- 并发一致性：签发在 `transaction.atomic()` 内一次 INSERT 完成；启停（`/status`）与续签（`/renew`）各自使用 `save(update_fields=[...])` 或单列 `.update(...)` 只改自己的字段，互不覆盖。

## 9. 测试计划

测试通过开发 Compose 容器内执行（`docker compose -f docker-compose.dev.yml exec -T backend python manage.py test accounts ai_review --keepdb`；项目 Makefile 当前无 `test` 目标，不使用 `make test`）。涉及 DB 的测试使用 `APITestCase`/`TestCase`（PostgreSQL 测试库），纯逻辑测试使用 `SimpleTestCase`。注：当前开发容器内 `template1` 的 collation 版本（2.36）与 OS（2.41）不一致，不带 `--keepdb` 新建 `test_homeops` 会报 collation mismatch，因此复用已存在的 `test_homeops`（2.41）执行；如需全新建库，需先在 db 容器执行 PostgreSQL 官方建议的 `ALTER DATABASE template1 REFRESH COLLATION VERSION;`（本次未改动模板库）。

| 层次 | 必测场景 | 验证方式 |
|---|---|---|
| Model / Service | 创建后 `key_ciphertext != 明文`、`hashed_key` 校验通过、`decrypt_user_api_key` 还原明文一致；`is_active` 默认 True 且可双向切换；删除 User 级联删除 Key | PostgreSQL `TestCase` |
| 认证类 | 带有效 Key 请求 `/api/auth/me` 返回 200 且为绑定用户（含 `user_id`/`username`）；Key 错误/被停用（Key `is_active=False`）/已过期/绑定用户 `is_active=False` 返回 401；停用后重新启用原 Key 恢复 200；不带 Key 带有效 JWT 仍 200；带无效 Key 时返回 401 而非匿名 403 | DRF `APIClient` |
| 管理接口 | 超管 JWT 创建返回 201 且含明文；普通用户 JWT 可创建/管理本人 Key（不传 `user_id` 默认绑定本人、传他人 `user_id` 返回 400、列表只返回本人、访问他人 prefix 的详情/reveal/status/renew 全部 404 且不改变他人 Key 状态）；用 API Key 调管理接口返回 401（验证防自举）；列表不泄露 `api_key`/`hashed_key`/`key_ciphertext`/`id`/`revoked`；`user_id` 不存在返回 400；不存在 prefix 返回 404；`/status` 停用→401→启用→200 往返与重复设置幂等 200；过期 Key 续签返回 200 且续签后原 Key 可重新通过认证（明文不变，且不改变手动 `is_active` 状态），`expiry_date` 非未来时间或为空返回 400；PUT/PATCH/DELETE 未映射方法返回 405 | DRF `APIClient` |
| 加密兼容 | 模拟密钥不匹配（`override_settings` / patch env 指向其他合法 Fernet key）调用 `reveal` 不泄露明文/密文且抛受控异常 | `patch` 环境变量 + `assertLogs` |
| 日志脱敏 | 认证失败与加密失败日志不包含完整 Key、密文或 `Authorization` 头 | `assertLogs` / 捕获日志 handler |
| 回归 | `python manage.py check` 通过；`accounts` 既有测试与 `ai_review` 既有测试全部通过 | 容器内 `manage.py test` |

## 10. 实施步骤与完成核对

### 已确认的边界决策

1. **保留 `reveal` 明文读取接口**：`GET /api/auth/api-keys/{prefix}/reveal`（JWT 登录可调，普通用户仅本人 Key、超管任意 Key）保留；列表与详情接口不返回明文。
2. **请求头为 `Authorization: Api-Key <key>`**：沿用库 `KeyParser` 默认解析规则，不设置 `API_KEY_CUSTOM_HEADER`，不改 CORS。
3. **`ai_review` 鉴权收紧**：`CodeReviewRunViewSet` 后续已按需求改为 `IsAuthenticated`，同时支持 API Key 与 JWT。
4. **提供续签接口且复用基类 `expiry_date`**：新增 `POST /api/auth/api-keys/{prefix}/renew` 更新过期时间（明文不变）；续签只改 `expiry_date`，不改动手动启停状态。
5. **用 `is_active` 可逆开关替代 `revoke` 单向吊销**：模型新增 `is_active`（默认 `True`），提供 `POST /api/auth/api-keys/{prefix}/status` 启用/停用（幂等，可反复切换）；库继承的 `revoked` 列保持默认 `False` 不用于业务，也不提供 `revoke` 接口。
6. **普通用户支持自助管理本人 Key + 个人中心页面**：管理接口权限从 `IsSuperuser` 放宽为 `IsAuthenticated`（JWT 限定）并叠加对象级本人过滤，普通用户跨用户访问 404；前端在个人中心「修改密码」Tab 正下方新增 `API Key` Tab，提供申请、列表、启停、查看明文与续签。

- [x] 上述 6 个小项已确认。
- [x] `requirements.txt` 与 `settings.py`（INSTALLED_APPS、DEFAULT_AUTHENTICATION_CLASSES）按文档更新，容器内依赖可用（当前运行容器内已临时 `pip install djangorestframework-api-key==3.1.0`，正式环境通过镜像构建按 `requirements.txt` 安装）。
- [x] 模型、服务（`accounts/api_key_services.py`）、认证类（`accounts/authentication.py`）、Serializer（`accounts/serializers.py`）、`UserApiKeyViewSet` 与 URL 按文档实现，迁移 `0002_userapikey` 由容器内命令生成并已执行 `migrate`。
- [x] 后端测试（`accounts` 9 个用例 + `ai_review` 11 个回归用例共 20 个，`--keepdb` 全通过）与 `manage.py check` 在容器内通过。
- [x] 前端个人中心 API Key 面板、弹窗、API 封装与中英文语言包已实现；Vitest 8 个用例通过、oxfmt/ESLint 通过、新增/修改文件 `vue-tsc` 零错误、`pnpm run build:web` 构建通过。

## 11. 前端个人中心设计（已实现）

### 背景与目标

- 让登录用户（含普通用户与超管）在个人中心自助管理**绑定当前账号**的 API Key，无需后端或超管人工代签。
- 入口位置：`frontend/web/src/views/_core/profile/index.vue` 的左侧竖排 Tab 列表中，放在「修改密码」（`value: 'password'`）之后、「新消息提醒」之前，新增项 `{ label: $t('page.profileApiKey.tab'), value: 'apiKey' }`；点击后右侧内容区渲染 `<ProfileApiKeySetting />`。

### 非目标

- 不在个人中心提供跨用户（指定其他 `user_id`）的 Key 管理视图（超管的全局 Key 查询仍通过接口完成，个人中心只传当前用户 `user_id` 查询自己名下的 Key）。
- 不做 Key 的删除或 `revoke` 入口（后端也未开放 DELETE / revoke）。
- 不新增路由文件、动态路由权限码或全局 Pinia Store。

### 模块边界与组件划分

全部落在主应用 `frontend/web` 现有 `accounts`/个人中心域内，不改动 `packages/` 或 `internal/`：

| 文件 | 职责 |
|---|---|
| `src/api/core/api-key.ts`（由 `src/api/core/index.ts` re-export） | 请求路径、`snake_case` 类型定义（`UserApiKeyApi` namespace）与 5 个 `requestClient` 请求函数；不含 UI 反馈或页面状态 |
| `src/views/_core/profile/api-key-setting.vue` | Tab 入口与列表主面板：工具栏（刷新、申请 API Key）、`NDataTable` 列渲染（`h()`）、行内启停开关、触发查看明文、组合 3 个弹窗、列表加载与竞态清理 |
| `src/views/_core/profile/api-key-create-modal.vue` | 申请弹窗：名称（必填、去空格 1–50 字符）+ 可选过期时间 `NDatePicker`（带 7/30/90 天快捷项，留空即永不过期），本地校验通过后调创建接口并 `emit('created', result)` |
| `src/views/_core/profile/api-key-renew-modal.vue` | 续签弹窗：默认带入当前未过期时间或 30 天后时间（必填且须晚于当前时间），调续签接口成功后 `message.success` 并 `emit('renewed')` |
| `src/views/_core/profile/api-key-key-modal.vue` | 明文展示弹窗：创建成功与「查看密钥」复用，仅展示 Key 明文本身（不展示请求头用法示例），提供「复制 Key」（`navigator.clipboard.writeText` + `execCommand` 降级）与关闭按钮 |
| `src/views/_core/profile/api-key-utils.ts` | 纯函数：`getApiKeyDisplayStatus`、`formatShortDateTime`（`MM-DD HH:mm`）、`formatExpiryDate`、`timestampToIso`、`isFutureTimestamp` |

### 交互流程与 API 契约

前端统一经 `requestClient`（baseURL 为 `/api`）调用，自动携带 JWT `Bearer` 头并按 `code === 0` 解包 `data`：

| 操作 | 前端调用 | 后端契约与前端处理 |
|---|---|---|
| 首次进入/刷新/增删状态后刷新列表 | `getUserApiKeyListApi({ user_id: currentUserId })` | `GET /api/auth/api-keys` → `UserApiKey[]`（后端对普通用户强制只返回本人，传 `user_id` 让超管在个人中心也只看到自己名下的 Key） |
| 申请 Key | `createUserApiKeyApi({ name, expiry_date, user_id })` | `POST /api/auth/api-keys` → 201，`CreateUserApiKeyResult` 含 `api_key`；成功后关闭申请表单、弹出 `api-key-key-modal` 展示明文并刷新列表 |
| 启停开关 | `updateUserApiKeyStatusApi(prefix, { is_active })` | `POST /api/auth/api-keys/{prefix}/status` → 200 返回最新 `UserApiKey`；受控 `NSwitch`（`:value="row.is_active"`）按 `prefix` 防重复点击，成功后就地替换该行并弹中英文提示，失败自动回退显示 |
| 查看明文 | `revealUserApiKeyApi(prefix)` | `GET .../{prefix}/reveal` → `{ prefix, api_key }`；按钮按 `prefix` 显示 loading 防连点，成功后打开明文弹窗 |
| 续签 | `renewUserApiKeyApi(prefix, { expiry_date })` | `POST .../{prefix}/renew` → 200；ISO 字符串（UTC `toISOString()`）传后端，续签不改明文与手动开关；成功后刷新列表 |

列表展示规范：
- 状态列用 `NTag` 短文案：`is_usable` → `可用`（success）；否则 `is_active=false` → `已停用`（default）；否则 `expiry_date <= now` → `已过期`（warning）；其余（如绑定用户被停用）→ `不可用`（error）。
- 时间列仅保留 `expiry_date` 与 `created` 两列，格式 `MM-DD HH:mm` 单行不换行，永不过期显示「永不过期」；名称列 `ellipsis: { tooltip: true }`。
- 列宽 `160+100+90+100+130+120+190 = 890`，`:scroll-x="890"`，操作列 `fixed: 'right'` 宽 190，前端 `:pagination="{ pageSize: 10 }"`。

### 加载、空、错误与并发状态

- **加载中**：首次加载与刷新时 `NDataTable` `loading=true`，刷新按钮同步 loading。
- **空数据**：`NDataTable` `#empty` 插槽渲染 `NEmpty` 显示引导文案。
- **列表加载失败**：全局 `errorMessageResponseInterceptor` 弹出后端安全 message；页面同时保留内联 `NAlert`（含「刷新」重试按钮），不吞错也不重复弹相同错误提示。
- **写操作失败**（名称重复/过期时间非法/解密失败 500 等）：弹窗内 `catch` 仅保持弹窗打开供用户修改重试（不关闭、不伪造成功），由全局拦截器统一提示后端 message。
- **并发与卸载清理**：列表请求使用 `loadSequence` 计数器 + `disposed` 标志丢弃过期响应；`onBeforeUnmount` 标记卸载并作废未完成请求；行级开关与查看明文用 `switchingPrefixes` / `revealingPrefixes` 数组按 `prefix` 去重防并发点击；明文弹窗关闭（`watch(keyModalVisible)` 为 false）时立即清空 `plainKey` 内存引用；弹窗每次打开时重置表单并 `nextTick` 调用 `restoreValidation()` 清理旧校验态。

### 权限与安全

- 所有管理接口仅认 JWT（后端 `authentication_classes = [JWTAuthentication]`），前端 `requestClient` 自动注入当前登录用户 JWT；页面本身对普通用户与超管均可见，无前端角色隐藏（后端才是安全边界，普通用户操作他人 Key 由后端强制 404/400 拦截）。
- 前端不在列表或 console 中输出 `api_key` 明文；明文只出现在明文弹窗 DOM 中，关闭弹窗即清空状态引用。

### i18n

- 所有新增可见文案均通过 `$t('page.profileApiKey.*')` 读取，同步维护在既有的 `src/locales/langs/zh-CN/page.json` 与 `en-US/page.json` 顶层兄弟键 `"profileApiKey"` 中（未新建独立 locale JSON 文件）；Tab 标题与 `tabs` 列表使用 `computed` 保证语言切换响应式更新。

### 依赖、发布与回滚

- **新依赖 / 新 Store / 新路由**：无新增（复用现有 `naive-ui`、`@vben/common-ui`、`@vben/stores`、`#/api/request` 与 `#/adapter/naive`）。
- **发布顺序**：后端先上线（放宽权限并兼容原有超管请求与旧字段），前端随后上线；旧前端未引用本面板，向后兼容。
- **回滚**：回滚前端代码只移除个人中心 Tab 即可；如需回滚后端权限收紧回 `IsSuperuser`，须同步恢复前端权限预期（普通用户将收到 403）。

### 前端验收与测试

- `web/src/api/core/__tests__/api-key.spec.ts`（4 个用例）：覆盖列表参数、创建、reveal、status、renew 的路径与请求体契约。
- `web/src/views/_core/profile/__tests__/api-key-utils.spec.ts`（4 个用例）：覆盖状态优先级、时间格式化、时间戳转换与未来校验、中英文 `page.json` 的 `profileApiKey` 键集合完全一致。
- 已执行验证：`vitest run` 8/8 通过；`oxfmt --check` 与 `eslint` 通过；`vue-tsc --noEmit --skipLibCheck` 本次新增/修改文件 0 报错（仓库其他 4 个旧测试文件因本地未安装 `@vue/test-utils` 存在既有报错）；`pnpm run build:web` 生产构建 11/11 成功。
