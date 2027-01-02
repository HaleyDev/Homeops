import { beforeEach, describe, expect, it, vi } from 'vitest';

import {
  getCodeReviewOverviewApi,
  getKnowledgeOverviewApi,
  getMCPOverviewApi,
  getMemoryOverviewApi,
  getSkillOverviewApi,
} from '#/api/system-setting';

const requestClient = vi.hoisted(() => ({
  get: vi.fn(),
}));

vi.mock('#/api/request', () => ({ requestClient }));

describe('overview api', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    requestClient.get.mockResolvedValue({});
  });

  it('请求 Skill 概览统计接口', async () => {
    await getSkillOverviewApi();
    expect(requestClient.get).toHaveBeenCalledWith(
      '/system-setting/overview/skills/',
    );
  });

  it('请求 MCP 概览统计接口', async () => {
    await getMCPOverviewApi();
    expect(requestClient.get).toHaveBeenCalledWith(
      '/system-setting/overview/mcp/',
    );
  });

  it('请求 Code Review 概览统计接口并默认带 14 天', async () => {
    await getCodeReviewOverviewApi();
    expect(requestClient.get).toHaveBeenCalledWith(
      '/system-setting/overview/code-review/',
      { params: { days: 14 } },
    );

    await getCodeReviewOverviewApi(30);
    expect(requestClient.get).toHaveBeenLastCalledWith(
      '/system-setting/overview/code-review/',
      { params: { days: 30 } },
    );
  });

  it('请求知识库和共享记忆概览统计接口', async () => {
    await getKnowledgeOverviewApi();
    expect(requestClient.get).toHaveBeenLastCalledWith(
      '/system-setting/overview/knowledge/',
    );

    await getMemoryOverviewApi();
    expect(requestClient.get).toHaveBeenLastCalledWith(
      '/system-setting/overview/memory/',
    );
  });
});
