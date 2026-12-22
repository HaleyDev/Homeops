import type { UserApiKeyApi } from '#/api/core';

import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  createUserApiKeyApi,
  getUserApiKeyListApi,
  renewUserApiKeyApi,
  revealUserApiKeyApi,
  updateUserApiKeyStatusApi,
} from '#/api/core';

const requestClient = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}));

vi.mock('#/api/request', () => ({ requestClient }));

const keyItem: UserApiKeyApi.UserApiKey = {
  created: '2026-12-22T02:00:00Z',
  expiry_date: '2027-01-22T02:00:00Z',
  is_active: true,
  is_usable: true,
  name: 'ci-bot',
  prefix: 'AbCd1234',
  user_id: 42,
  username: 'alice',
};

beforeEach(() => {
  vi.clearAllMocks();
});

describe('User API Key API', () => {
  it('查询列表时透传 user_id 过滤参数并返回解包数组', async () => {
    requestClient.get.mockResolvedValue([keyItem]);

    await expect(getUserApiKeyListApi({ user_id: 42 })).resolves.toEqual([
      keyItem,
    ]);
    expect(requestClient.get).toHaveBeenCalledWith('/auth/api-keys', {
      params: { user_id: 42 },
    });
  });

  it('查询列表不传参数时按当前用户返回', async () => {
    requestClient.get.mockResolvedValue([]);

    await expect(getUserApiKeyListApi()).resolves.toEqual([]);
    expect(requestClient.get).toHaveBeenCalledWith('/auth/api-keys', {
      params: undefined,
    });
  });

  it('创建 API Key 返回含明文的结果', async () => {
    const result: UserApiKeyApi.CreateUserApiKeyResult = {
      ...keyItem,
      api_key: 'AbCd1234.secretvalue',
    };
    requestClient.post.mockResolvedValue(result);

    const params = {
      expiry_date: keyItem.expiry_date,
      name: 'ci-bot',
      user_id: 42,
    };
    await expect(createUserApiKeyApi(params)).resolves.toEqual(result);
    expect(requestClient.post).toHaveBeenCalledWith('/auth/api-keys', params);
  });

  it('读取明文、切换启停和续签分别命中对应子路径', async () => {
    requestClient.get.mockResolvedValue({
      api_key: 'AbCd1234.secretvalue',
      prefix: keyItem.prefix,
    });
    await revealUserApiKeyApi(keyItem.prefix);
    expect(requestClient.get).toHaveBeenCalledWith(
      '/auth/api-keys/AbCd1234/reveal',
    );

    requestClient.post.mockResolvedValue({
      ...keyItem,
      is_active: false,
      is_usable: false,
    });
    await updateUserApiKeyStatusApi(keyItem.prefix, { is_active: false });
    expect(requestClient.post).toHaveBeenCalledWith(
      '/auth/api-keys/AbCd1234/status',
      { is_active: false },
    );

    requestClient.post.mockResolvedValue(keyItem);
    await renewUserApiKeyApi(keyItem.prefix, {
      expiry_date: '2027-06-01T00:00:00Z',
    });
    expect(requestClient.post).toHaveBeenCalledWith(
      '/auth/api-keys/AbCd1234/renew',
      { expiry_date: '2027-06-01T00:00:00Z' },
    );
  });
});
