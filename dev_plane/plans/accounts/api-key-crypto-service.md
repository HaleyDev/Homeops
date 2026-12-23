# 开发计划：明文加密落库与签发/解密服务（accounts-api-key / 子项 2）

| 项目 | 内容 |
| --- | --- |
| Feature ID | `accounts-api-key`（子 Feature：加密封装与签发服务） |
| 所属模块 | 账户与认证（backend/accounts） |
| 状态 / 优先级 | 已完成 / P1（`accounts/api_key_services.py` 已实现并通过测试） |
| 里程碑 | M4 平台增强：2026-12-22 ~ 2027-01-05 |
| 涉及范围 | 新增 `accounts/api_key_services.py`；复用 `system_setting/crypto.py` |
| 前置依赖 | 子项 1（`UserApiKey` 模型与迁移已就绪） |

## 关联设计文档

- [API Key 鉴权设计](obsidian://open?vault=notes&file=homeops/accounts-auth/api-key-auth-design)：第 2 节（现有实现与依赖边界）、第 5.2 节（加密封装与业务服务）、第 5.7 节（日志规范）、第 8 节（安全与一致性）。
- [系统设置与 LLM 配置设计](obsidian://open?vault=notes&file=homeops/system-setting/system-setting-llm-config-design)：`SYSTEM_SETTING_ENCRYPTION_KEY` 与 Fernet 加解密来源。

## 现在要做什么

实现 `accounts` 内部的 Key 签发与明文解密服务，确保明文 Key 只以 Fernet 密文落库、库内哈希供认证校验，且不引入新的密钥环境变量。

明确不做：不做 HTTP 接口、不轮换或修改 `SYSTEM_SETTING_ENCRYPTION_KEY` 配置。

## 需要做哪些东西

1. **复用现有加密函数**：直接 import `system_setting.crypto.encrypt_api_key` 与 `system_setting.crypto.decrypt_api_key`（依赖方向 `accounts` → `system_setting.crypto`，单向无循环依赖）。加密返回 `(ciphertext, version)` 元组，只取 `ciphertext` 写入 `key_ciphertext`，版本号忽略不存列。
2. **新建 `backend/accounts/api_key_services.py`**，实现：
   - `create_user_api_key(*, user, name, expiry_date=None) -> tuple[UserApiKey, str]`：
     - 构造 `obj = UserApiKey(user=user, name=name, expiry_date=expiry_date)`；
     - 调用 `UserApiKey.objects.assign_key(obj)`（库 public 方法，填充 `id`/`prefix`/`hashed_key` 并返回明文 `plaintext`，**不执行 save**）；
     - 调用 `ciphertext, _ = encrypt_api_key(plaintext)` 取密文赋给 `obj.key_ciphertext`（版本号忽略，不存列）；
     - 外层 `transaction.atomic()` 包裹单次 `obj.save()`（一次 INSERT 落库，不做二次 UPDATE）；
     - 捕获 `IntegrityError`（如极低概率 `prefix` 碰撞）转为 DRF `ValidationError('API key collision, please retry.')` 并 `raise ... from exc`；
     - 返回 `(obj, plaintext)`。
   - `decrypt_user_api_key(api_key_obj: UserApiKey) -> str`：调用 `decrypt_api_key(api_key_obj.key_ciphertext)` 返回明文。
3. **加密异常封装**：捕获 `system_setting.crypto.APIKeyEncryptionError`（加密或解密失败），转为 DRF `APIException`（HTTP 500，`detail='API key encryption is unavailable.'`），不暴露密钥配置或底层异常内容。
4. **结构化日志**（`structlog.get_logger(__name__)`）：
   - 签发成功：`logger.info('user_api_key_created', key_prefix=obj.prefix, user_id=user.id)`；
   - 加密/解密失败：`logger.error('user_api_key_crypto_failed', operation=..., key_prefix=obj.prefix)`；
   - 禁止打印明文、`key_ciphertext`、密钥或完整请求信息。
5. **注释与异常文案**：docstring 与说明性注释用中文，异常 `detail` 全部用英文。

## 交付内容

- 新增 `backend/accounts/api_key_services.py`（无额外配置项、无迁移）。
- 服务层可被后续管理接口直接调用的稳定契约。

## 验收标准

- 调用 `create_user_api_key` 后数据库该行 `key_ciphertext` 不等于明文、`hashed_key` 与明文不同；用 `api_key_obj.is_valid(plaintext)` 校验返回 `True`。
- `decrypt_user_api_key(api_key_obj)` 返回值与创建时返回的 `plaintext` 完全一致。
- 模拟错误的 `SYSTEM_SETTING_ENCRYPTION_KEY` 环境变量时，解密失败抛出受控的英文 500 异常，不泄露密文或明文。
