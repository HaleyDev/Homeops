import { beforeEach, describe, expect, it, vi } from 'vitest';

import agentCenterRoutes from '#/router/routes/modules/agent-center';

import { getMCPDomainsApi } from '#/api/agent-center';

import {
  buildMcpConfig,
  buildMcpEndpointUrl,
} from '../utils';

const http = vi.hoisted(() => ({
  request: vi.fn(),
  get: vi.fn(),
}));

vi.mock('#/api/request', () => ({ requestClient: http }));

describe('agent-center 路由与菜单', () => {
  it('包含 MCP Hub（仅超管）与 Skill Hub（所有登录用户）两个子菜单', () => {
    const parent = agentCenterRoutes[0]!;
    expect(parent).toMatchObject({
      name: 'AgentCenter',
      path: '/agent-center',
      redirect: '/agent-center/mcp',
    });
    expect(parent.meta?.authority).toBeUndefined();

    const mcp = parent.children?.find((item) => item.name === 'AgentCenterMcp');
    const skillHub = parent.children?.find((item) => item.name === 'SkillHub');
    expect(mcp?.meta?.authority).toEqual(['super']);
    expect(skillHub?.meta?.authority).toBeUndefined();
  });
});

describe('agent-center MCP API', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    http.get.mockResolvedValue([]);
  });

  it('只通过 Django /mcp-gateway/domains/ 查询已注册服务', async () => {
    await getMCPDomainsApi();
    expect(http.get).toHaveBeenCalledWith('/mcp-gateway/domains/');
    expect(http.request).not.toHaveBeenCalled();
  });
});

describe('MCP 接入配置片段生成', () => {
  const demo = { domain_key: 'demo', url_path: '/mcp/demo' };
  const search = { domain_key: 'search', url_path: '/mcp/search' };

  it('端点与当前页面同源拼接', () => {
    expect(buildMcpEndpointUrl('/mcp/demo')).toBe(`${window.location.origin}/mcp/demo`);
    expect(buildMcpEndpointUrl('mcp/demo')).toBe(`${window.location.origin}/mcp/demo`);
  });

  it('支持一次生成多个 MCP 的同源 mcpServers JSON，并填入所选 API Key', () => {
    const fallback = JSON.parse(buildMcpConfig([demo, search]));
    expect(Object.keys(fallback.mcpServers)).toEqual(['demo', 'search']);
    expect(fallback.mcpServers.demo).toEqual({
      type: 'http',
      url: `${window.location.origin}/mcp/demo`,
      headers: { Authorization: 'Api-Key YOUR_API_KEY' },
    });

    const withKey = JSON.parse(
      buildMcpConfig([search], { apiKey: '  secret-key  ' }),
    );
    expect(Object.keys(withKey.mcpServers)).toEqual(['search']);
    expect(withKey.mcpServers.search.url).toBe(`${window.location.origin}/mcp/search`);
    expect(withKey.mcpServers.search.headers.Authorization).toBe('Api-Key secret-key');
  });
});
