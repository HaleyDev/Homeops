import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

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

  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it('端点默认直连当前主机名的 8011 MCP 端口，不使用页面同源端口', () => {
    vi.stubEnv('VITE_MCP_BASE_URL', '');
    const expectedBase = `${window.location.protocol}//${window.location.hostname}:8011`;
    expect(buildMcpEndpointUrl('/mcp/demo')).toBe(`${expectedBase}/mcp/demo`);
    expect(buildMcpEndpointUrl('mcp/demo')).toBe(`${expectedBase}/mcp/demo`);
    expect(buildMcpEndpointUrl('/mcp/demo')).not.toContain(':5888');
  });

  it('优先使用 VITE_MCP_BASE_URL 并去掉末尾斜杠', () => {
    vi.stubEnv('VITE_MCP_BASE_URL', 'http://mcp.internal:8011/');
    expect(buildMcpEndpointUrl('/mcp/demo')).toBe('http://mcp.internal:8011/mcp/demo');
  });

  it('支持一次生成多个直连 MCP 服务的 mcpServers JSON，并填入所选 API Key', () => {
    vi.stubEnv('VITE_MCP_BASE_URL', 'http://localhost:8011');
    const fallback = JSON.parse(buildMcpConfig([demo, search]));
    expect(Object.keys(fallback.mcpServers)).toEqual(['demo', 'search']);
    expect(fallback.mcpServers.demo).toEqual({
      type: 'http',
      url: 'http://localhost:8011/mcp/demo',
      headers: { Authorization: 'Api-Key YOUR_API_KEY' },
    });

    const withKey = JSON.parse(
      buildMcpConfig([search], { apiKey: '  secret-key  ' }),
    );
    expect(Object.keys(withKey.mcpServers)).toEqual(['search']);
    expect(withKey.mcpServers.search.url).toBe('http://localhost:8011/mcp/search');
    expect(withKey.mcpServers.search.headers.Authorization).toBe('Api-Key secret-key');
  });
});
