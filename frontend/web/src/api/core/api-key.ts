import { requestClient } from '#/api/request';

export namespace UserApiKeyApi {
  /** API Key 列表/详情输出（不含明文、密文、哈希与内部主键） */
  export interface UserApiKey {
    created: string;
    expiry_date: null | string;
    is_active: boolean;
    is_usable: boolean;
    name: string;
    prefix: string;
    user_id: number;
    username: string;
  }

  /** 创建 API Key 入参 */
  export interface CreateUserApiKeyParams {
    expiry_date?: null | string;
    name: string;
    user_id?: number;
  }

  /** 创建结果，额外携带一次明文（后续仍可通过 reveal 查看） */
  export interface CreateUserApiKeyResult extends UserApiKey {
    api_key: string;
  }

  /** reveal 明文读取结果 */
  export interface RevealUserApiKeyResult {
    api_key: string;
    prefix: string;
  }

  /** 启停开关入参 */
  export interface UpdateUserApiKeyStatusParams {
    is_active: boolean;
  }

  /** 续签入参 */
  export interface RenewUserApiKeyParams {
    expiry_date: string;
  }
}

/**
 * 查询 API Key 列表（普通用户后端强制只返回本人 Key；超管支持 user_id 过滤）
 */
export async function getUserApiKeyListApi(params?: {
  user_id?: number;
}): Promise<UserApiKeyApi.UserApiKey[]> {
  return requestClient.get<UserApiKeyApi.UserApiKey[]>('/auth/api-keys', {
    params,
  });
}

/**
 * 申请（签发）API Key
 */
export async function createUserApiKeyApi(
  data: UserApiKeyApi.CreateUserApiKeyParams,
): Promise<UserApiKeyApi.CreateUserApiKeyResult> {
  return requestClient.post<UserApiKeyApi.CreateUserApiKeyResult>(
    '/auth/api-keys',
    data,
  );
}

/**
 * 查看解密后的 API Key 明文
 */
export async function revealUserApiKeyApi(
  prefix: string,
): Promise<UserApiKeyApi.RevealUserApiKeyResult> {
  return requestClient.get<UserApiKeyApi.RevealUserApiKeyResult>(
    `/auth/api-keys/${encodeURIComponent(prefix)}/reveal`,
  );
}

/**
 * 启用/停用 API Key（可逆开关）
 */
export async function updateUserApiKeyStatusApi(
  prefix: string,
  data: UserApiKeyApi.UpdateUserApiKeyStatusParams,
): Promise<UserApiKeyApi.UserApiKey> {
  return requestClient.post<UserApiKeyApi.UserApiKey>(
    `/auth/api-keys/${encodeURIComponent(prefix)}/status`,
    data,
  );
}

/**
 * 续签 API Key（只改过期时间，不改变明文与启停开关）
 */
export async function renewUserApiKeyApi(
  prefix: string,
  data: UserApiKeyApi.RenewUserApiKeyParams,
): Promise<UserApiKeyApi.UserApiKey> {
  return requestClient.post<UserApiKeyApi.UserApiKey>(
    `/auth/api-keys/${encodeURIComponent(prefix)}/renew`,
    data,
  );
}
