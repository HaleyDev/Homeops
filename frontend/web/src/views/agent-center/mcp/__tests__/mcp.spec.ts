import type { UserApiKeyApi } from '#/api/core';
import type { MCPDomainInfo } from '#/api/agent-center/mcp';

import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { message } from '#/adapter/naive';

import MCPConfigModal from '../components/mcp-config-modal.vue';
import MCPDetailModal from '../components/mcp-detail-modal.vue';
import MCPView from '../index.vue';

const api = vi.hoisted(() => ({
  getMCPDomainsApi: vi.fn(),
  getUserApiKeyListApi: vi.fn(),
  revealUserApiKeyApi: vi.fn(),
}));

const routerPush = vi.hoisted(() => vi.fn());

vi.mock('#/api/agent-center', () => ({ getMCPDomainsApi: api.getMCPDomainsApi }));
vi.mock('#/api/core', () => ({
  getUserApiKeyListApi: api.getUserApiKeyListApi,
  revealUserApiKeyApi: api.revealUserApiKeyApi,
}));
vi.mock('@vben/stores', () => ({
  useUserStore: () => ({ userInfo: { userId: 42 } }),
}));
vi.mock('vue-router', () => ({
  useRouter: () => ({ push: routerPush }),
}));
vi.mock('#/adapter/naive', () => ({
  message: { error: vi.fn(), success: vi.fn() },
}));
vi.mock('#/locales', () => ({
  $t: (key: string, params?: Record<string, unknown>) =>
    params ? `${key} ${Object.values(params).join(' ')}` : key,
}));

enableAutoUnmount(afterEach);

const stubs = {
  Alert: { name: 'NAlert', template: '<div class="alert-stub"><slot /></div>' },
  Checkbox: {
    name: 'NCheckbox',
    props: { checked: Boolean, indeterminate: Boolean },
    emits: ['update:checked'],
    template: '<span class="checkbox-stub" />',
  },
  Button: {
    name: 'NButton',
    props: { disabled: Boolean, loading: Boolean },
    emits: ['click'],
    template:
      '<button :disabled="disabled" @click="$emit(\'click\')"><slot /></button>',
  },
  Empty: { name: 'NEmpty', template: '<div class="empty-stub" />' },
  Modal: {
    name: 'NModal',
    props: { show: Boolean },
    emits: ['update:show'],
    template: '<div v-if="show" class="modal-stub"><slot /></div>',
  },
  Select: {
    name: 'NSelect',
    props: {
      loading: Boolean,
      multiple: Boolean,
      options: {
        type: Array as () => Array<{ label: string; value: string }>,
        default: () => [],
      },
      value: { type: [String, Array], default: null },
    },
    emits: ['update:value'],
    template: '<div class="select-stub" />',
  },
  Spin: { name: 'NSpin', template: '<div><slot /></div>' },
  Table: { name: 'NTable', template: '<table><slot /></table>' },
  Tag: { name: 'NTag', template: '<span><slot /></span>' },
};

function domain(overrides: Partial<MCPDomainInfo> = {}): MCPDomainInfo {
  return {
    description: '演示服务描述',
    display_name: '演示服务',
    domain_key: 'demo',
    tools: [
      { description: '回显消息', name: 'echo_context', read_only: true },
      { description: '数字相加', name: 'add_numbers', read_only: true },
    ],
    url_path: '/mcp/demo',
    ...overrides,
  };
}

function apiKey(
  prefix: string,
  overrides: Partial<UserApiKeyApi.UserApiKey> = {},
): UserApiKeyApi.UserApiKey {
  return {
    created: '2026-12-26T10:00:00Z',
    expiry_date: null,
    is_active: true,
    is_usable: true,
    name: `key-${prefix}`,
    prefix,
    user_id: 42,
    username: 'haley',
    ...overrides,
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  api.getMCPDomainsApi.mockResolvedValue([
    domain(),
    domain({
      description: '知识检索服务',
      display_name: '搜索服务',
      domain_key: 'search',
      tools: [{ description: '全文检索', name: 'query_docs', read_only: false }],
      url_path: '/mcp/search',
    }),
  ]);
  api.getUserApiKeyListApi.mockResolvedValue([
    apiKey('pk-first'),
    apiKey('pk-disabled', { is_active: false, is_usable: false }),
    apiKey('pk-second'),
  ]);
  api.revealUserApiKeyApi.mockImplementation(async (prefix: string) => ({
    api_key: `plain-${prefix}`,
    prefix,
  }));
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true,
    value: { writeText: vi.fn().mockResolvedValue(undefined) },
  });
});

afterEach(() => {
  vi.clearAllMocks();
});

function mountPage() {
  return mount(MCPView, { global: { stubs } });
}

describe('agent-center MCP Hub 列表、详情与统一配置', () => {
  it('以列表展示 MCP 服务，行内带勾选框且未勾选时禁用生成按钮', async () => {
    const wrapper = mountPage();
    await flushPromises();

    const rows = wrapper.findAll('tbody tr.mcp-row');
    expect(rows).toHaveLength(2);
    expect(rows[0]!.text()).toContain('演示服务');
    expect(rows[1]!.text()).toContain('search');
    expect(wrapper.findAll('.detail-btn')).toHaveLength(2);
    expect(wrapper.find('.generate-config-btn').attributes('disabled')).toBeDefined();
  });

  it('详情弹窗只展示方法名称和描述，不展示配置信息', async () => {
    const wrapper = mountPage();
    await flushPromises();

    await wrapper.findAll('.detail-btn')[1]!.trigger('click');
    await flushPromises();

    const modal = wrapper.findComponent(MCPDetailModal);
    expect(modal.props('show')).toBe(true);
    expect(modal.props('domain')?.domain_key).toBe('search');

    const methodItems = modal.findAll('.method-item');
    expect(methodItems).toHaveLength(1);
    expect(methodItems[0]!.text()).toContain('query_docs');
    expect(methodItems[0]!.text()).toContain('全文检索');
    expect(modal.find('.config-preview').exists()).toBe(false);
    expect(modal.findAllComponents({ name: 'NSelect' })).toHaveLength(0);
  });

  it('表格勾选单个或多个 MCP 后，通过统一按钮生成所选服务的配置', async () => {
    const wrapper = mountPage();
    await flushPromises();

    expect(api.getUserApiKeyListApi).toHaveBeenCalledWith({ user_id: 42 });
    expect(api.revealUserApiKeyApi).toHaveBeenCalledWith('pk-first');

    // 只勾选第一行 demo
    await wrapper
      .findAll('tbody tr.mcp-row')[0]!
      .findComponent({ name: 'NCheckbox' })
      .vm.$emit('update:checked', true);
    expect(wrapper.find('.generate-config-btn').attributes('disabled')).toBeUndefined();

    await wrapper.find('.generate-config-btn').trigger('click');
    await flushPromises();

    const modal = wrapper.findComponent(MCPConfigModal);
    expect(modal.props('show')).toBe(true);
    expect(modal.props('selectedDomains').map((d: MCPDomainInfo) => d.domain_key)).toEqual(['demo']);
    const singleJson = JSON.parse(modal.find('.config-preview').text());
    expect(Object.keys(singleJson.mcpServers)).toEqual(['demo']);
    expect(singleJson.mcpServers.demo.url).toBe(
      `${window.location.protocol}//${window.location.hostname}:8011/mcp/demo`,
    );
    expect(singleJson.mcpServers.demo.headers.Authorization).toBe('Api-Key plain-pk-first');

    // 弹窗内不再提供 MCP 选择，关闭后通过表头全选两个 MCP，并切换 Key 复制
    expect(modal.findAllComponents({ name: 'NSelect' })).toHaveLength(1);
    modal.vm.$emit('update:show', false);
    await flushPromises();

    const headerCheckbox = wrapper.find('thead').findComponent({ name: 'NCheckbox' });
    await headerCheckbox.vm.$emit('update:checked', true);
    await wrapper.find('.generate-config-btn').trigger('click');
    await flushPromises();

    const bothJson = JSON.parse(modal.find('.config-preview').text());
    expect(Object.keys(bothJson.mcpServers)).toEqual(['demo', 'search']);

    modal
      .findComponent({ name: 'NSelect' })
      .vm.$emit('update:value', 'pk-second');
    await flushPromises();
    expect(api.revealUserApiKeyApi).toHaveBeenLastCalledWith('pk-second');

    await modal.find('.config-copy-btn').trigger('click');
    await flushPromises();
    expect(navigator.clipboard.writeText).toHaveBeenCalledTimes(1);
    const copied = vi.mocked(navigator.clipboard.writeText).mock.calls[0]![0];
    const parsed = JSON.parse(copied);
    expect(Object.keys(parsed.mcpServers)).toEqual(['demo', 'search']);
    expect(parsed.mcpServers.search.headers.Authorization).toBe('Api-Key plain-pk-second');
    expect(message.success).toHaveBeenCalledTimes(1);
  });

  it('当前账号无可用 Key 时回退占位符，可跳转个人中心管理', async () => {
    api.getUserApiKeyListApi.mockResolvedValueOnce([
      apiKey('pk-off', { is_usable: false }),
    ]);
    const wrapper = mountPage();
    await flushPromises();
    expect(api.revealUserApiKeyApi).not.toHaveBeenCalled();

    await wrapper
      .findAll('tbody tr.mcp-row')[0]!
      .findComponent({ name: 'NCheckbox' })
      .vm.$emit('update:checked', true);
    await wrapper.find('.generate-config-btn').trigger('click');
    await flushPromises();

    const modal = wrapper.findComponent(MCPConfigModal);
    expect(modal.props('apiKeys')).toEqual([]);
    expect(modal.text()).toContain('noApiKeyTip');
    expect(modal.find('.config-preview').text()).toContain('YOUR_API_KEY');

    await modal.find('.go-profile-btn').trigger('click');
    await flushPromises();
    expect(routerPush).toHaveBeenCalledWith('/profile');
    expect(modal.props('show')).toBe(false);
  });

  it('首次加载失败展示错误并支持重试', async () => {
    api.getMCPDomainsApi.mockRejectedValueOnce(new Error('network'));
    const wrapper = mountPage();
    await flushPromises();

    expect(wrapper.find('.alert-stub').exists()).toBe(true);
    expect(wrapper.findAll('tbody tr.mcp-row')).toHaveLength(0);

    await wrapper
      .findAll('button')
      .find((btn) => btn.text().includes('retry'))!
      .trigger('click');
    await flushPromises();
    expect(wrapper.findAll('tbody tr.mcp-row')).toHaveLength(2);
  });
});
