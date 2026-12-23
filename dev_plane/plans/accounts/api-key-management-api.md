# 开发计划：Key 管理接口与路由（accounts-api-key / 子项 4）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `accounts-api-key`（子 Feature：管理接口） |
| 所属模块 | 账户与认证（backend/accounts） |
| 状态 / 优先级 | 已完成 / P1（`UserApiKeyViewSet`、Serializer 与 5 条路由已实现并通过测试） |
| 里程碑 | M4 平台增强：2026-12-22 ~ 2027-01-05 |
| 涉及范围 | 新增 `accounts/serializers.py`；修改 `accounts/views.py`、`accounts/urls.py` |
| 前置依赖 | 子项 2（签发/解密服务）、子项 3（认证类已注册，便于联调防自举） |

## 关联设计文档

- [API Key 鉴权设计](obsidian://open?vault=notes&file=homeops/accounts-auth/api-key-auth-design)：第 4 节（接口与数据契约、状态码与错误契约）、第 5.4～5.7 节（Serializer、View、URL、日志）、第 8 节（防自举与明文保护）。

## 现在要做什么

提供 JWT 登录用户可用的 API Key 签发、列表、详情、明文读取（reveal）、启停（status，可逆开关）与续签（renew）接口，强制使用 JWT 认证防自举，URL 使用 8 位 `prefix` 标识资源。超管可跨用户管理；普通用户只能申请/查看/启停/续签/reveal 本人名下 Key（操作他人 Key 返回 404）。不使用库的单向吊销（`revoke`）接口。

说明：前端个人中心「API Key」Tab 已基于本接口实现（详见设计文档第 11 节）；列表不做服务端分页改动（沿用项目默认不分页）。

## 需要做哪些东西

1. **Serializer**：新建 `backend/accounts/serializers.py`：
   - `UserApiKeyCreateSerializer`：`user_id`（`IntegerField(min_value=1, required=False)`，超管必填、普通用户省略即绑定本人）、`name`（`CharField(max_length=50, trim_whitespace=True, allow_blank=False)`）、`expiry_date`（`DateTimeField(required=False, allow_null=True)`）；校验 `expiry_date` 若传值必须晚于 `timezone.now()`；传 `user_id` 时校验对应用户存在，不存在抛 `ValidationError('User does not exist.')`。
   - `UserApiKeyStatusSerializer`：`is_active`（`BooleanField(required=True)`，不接受 `null`）。
   - `UserApiKeyRenewSerializer`：`expiry_date`（`DateTimeField(required=True, allow_null=False)`）；`validate_expiry_date` 校验必须晚于 `timezone.now()`，否则抛 `ValidationError('Expiry date must be in the future.')`。
   - `UserApiKeySerializer`（只读）：输出 `prefix`、`name`、`user_id`、`username`（`source='user.username'`）、`is_active`、`expiry_date`、`created` 及 `SerializerMethodField` 计算的 `is_usable`（`obj.is_active and not obj.has_expired and obj.user.is_active`）。**不包含 `id`、`hashed_key`、`key_ciphertext`、`api_key`、`revoked`**。
2. **ViewSet**：在 `backend/accounts/views.py` 新增单个 `UserApiKeyViewSet(ApiResponseMixin, viewsets.ModelViewSet)`（基于 ModelViewSet，复用 `list`/`create`/`retrieve`/`get_object`），类上统一声明：
   - `authentication_classes = [JWTAuthentication]`（显式写死 JWT，API Key 不可调用管理接口）；
   - `permission_classes = [IsAuthenticated]`（JWT 登录可用；超管跨用户管理，普通用户在 `get_queryset()` 强制 `filter(user=request.user)` 只能管理本人 Key，跨用户访问返回 404）；
   - `lookup_field = 'prefix'`（URL 用 8 位 `prefix` 定位，不用主键 `id`）；
   - `get_serializer_class()` 按 `self.action` 分支：`create` → CreateSerializer，`status` → StatusSerializer，`renew` → RenewSerializer，其余 → 只读 `UserApiKeySerializer`；
   - `get_queryset()`：`UserApiKey.objects.select_related('user').order_by('-created')`，支持可选 `?user_id=` 过滤（非正整数抛 400）；覆写 `get_object()` 把 `Http404` 转成 `NotFound('API key not found.')`。
   - 方法实现：
     - `create`：用 `UserApiKeyCreateSerializer` 校验后调 `create_user_api_key(...)` 拿 `(obj, plaintext)`，在 `UserApiKeySerializer(obj).data` 副本上显式追加 `api_key=plaintext`，返回 **HTTP 201**（经 `ApiResponseMixin` 包装）；
     - `retrieve`：复用基类实现，返回单条序列化结果（不含明文）；
     - `reveal`：返回 `ok({'prefix': obj.prefix, 'api_key': decrypt_user_api_key(obj)})`；解密失败由服务层转英文 500，不回退输出密文；
     - `status`：用 `UserApiKeyStatusSerializer` 校验入参，`obj.is_active = value` 后执行 `obj.save(update_fields=['is_active'])` 只更新启停列（重复传相同状态幂等返回 200），记录 `logger.info('user_api_key_status_changed', key_prefix=obj.prefix, user_id=obj.user_id, is_active=obj.is_active)`，返回 `ok(UserApiKeySerializer(obj).data)`；
     - `renew`：用 `UserApiKeyRenewSerializer` 校验入参，执行 `obj.expiry_date = value; obj.save(update_fields=['expiry_date'])` 只更新单列：
       - 续签**不改变手动启停开关 `is_active`**，也不改动 `hashed_key`/`key_ciphertext`/明文（原 Key 字符串继续有效，响应不返回明文）；
       - 成功记录 `logger.info('user_api_key_renewed', key_prefix=obj.prefix, user_id=obj.user_id)`，返回 `ok(UserApiKeySerializer(obj).data)`（`is_usable` 按最新 `is_active` 与 `expiry_date` 重算）。
3. **路由**：在 `backend/accounts/urls.py` 用显式 `.as_view({...})` 动作映射（**不使用 `DefaultRouter` 全量注册**，未映射的 `PUT`/`PATCH`/`DELETE` 自动返回 405），沿用无尾斜杠风格：
   - `path('auth/api-keys', UserApiKeyViewSet.as_view({'get': 'list', 'post': 'create'}), name='api-key-list-create')`
   - `path('auth/api-keys/<str:prefix>', UserApiKeyViewSet.as_view({'get': 'retrieve'}), name='api-key-detail')`
   - `path('auth/api-keys/<str:prefix>/reveal', UserApiKeyViewSet.as_view({'get': 'reveal'}), name='api-key-reveal')`
   - `path('auth/api-keys/<str:prefix>/status', UserApiKeyViewSet.as_view({'post': 'status'}), name='api-key-status')`
   - `path('auth/api-keys/<str:prefix>/renew', UserApiKeyViewSet.as_view({'post': 'renew'}), name='api-key-renew')`
   - 确认 `<str:prefix>` 不匹配 `/`，不会吞掉 `reveal`/`status`/`renew` 子路径。

## 交付内容

- 新增 `backend/accounts/serializers.py`。
- 更新后的 `backend/accounts/views.py`（新增 1 个 `UserApiKeyViewSet`，既有视图不动）、`backend/accounts/urls.py`（新增 5 条 `path` 对应 6 个 HTTP 端点）。
- 所有成功响应为 `{"code": 0, "data": ..., "message": "OK"}` 格式。

## 验收标准

- 超管 JWT 调 `POST /api/auth/api-keys`（入参 `user_id`、`name`、可选 `expiry_date`）返回 201，响应 `data.api_key` 为可用明文，`data.prefix` 为 8 位字符串；数据库中同时存有 `hashed_key` 与可解密的 `key_ciphertext`。
- `GET /api/auth/api-keys` 与详情接口的响应中不含 `id`、`hashed_key`、`key_ciphertext`、`revoked` 字段；支持 `?user_id=` 过滤；`reveal` 返回的明文与创建时返回的一致。
- 非超管 JWT 可自助管理本人 Key（列表只返回本人、不传 `user_id` 创建默认绑定本人、传他人 `user_id` 创建返回 400、访问他人 prefix 的详情/动作返回 404）；携带 Key 调管理接口返回 401（因强制 JWT 认证）；不存在的 `prefix` 返回 404；调 `POST .../status` 传 `is_active=false` 停用后该 Key 业务请求返回 401（`API key is disabled.`），再传 `is_active=true` 启用后原 Key 恢复 200，重复设置同一状态幂等返回 200；`is_active` 缺失或 `null` 返回 400。
- 对已过期且 `is_active=True` 的 Key 调 `POST .../renew` 传入未来 `expiry_date` 返回 200，原 Key 字符串可重新通过业务认证；对被手动停用（`is_active=False`）的 Key 调续签返回 200 且 `expiry_date` 更新，但 `is_active` 仍为 `False`、业务认证仍返回 401（需再调 `/status` 启用）；传入非未来时间或 `null` 返回 400。
