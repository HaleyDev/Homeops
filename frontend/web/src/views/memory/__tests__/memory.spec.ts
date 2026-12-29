import type { MemoryDocument } from '#/api/memory';

import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import MemoryView from '../index.vue';

const api = vi.hoisted(() => ({
  acquireMemoryEditLockApi: vi.fn(),
  createMemoryApi: vi.fn(),
  deleteMemoryApi: vi.fn(),
  getMemoriesApi: vi.fn(),
  getMemoryApi: vi.fn(),
  releaseMemoryEditLockApi: vi.fn(),
  renewMemoryEditLockApi: vi.fn(),
  updateMemoryApi: vi.fn(),
  vectorizeMemoryApi: vi.fn(),
}));

vi.mock('#/api/memory', () => api);
vi.mock('#/adapter/naive', () => ({
  dialog: { warning: vi.fn() },
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
}));
vi.mock('@vben/icons', () => ({
  IconifyIcon: { props: ['icon'], template: '<span :data-icon="icon" />' },
}));
vi.mock('@vben/stores', () => ({
  useUserStore: () => ({
    userInfo: { userId: 1, roles: ['super'] },
    userRoles: ['super'],
  }),
}));
vi.mock('#/locales', () => ({
  $t: (key: string, params?: Record<string, unknown>) =>
    params ? `${key}:${Object.values(params).join(',')}` : key,
}));

enableAutoUnmount(afterEach);

const stubs = {
  Card: {
    name: 'NCard',
    template:
      '<section class="card-stub"><header><slot name="header" /></header><div class="extra"><slot name="header-extra" /></div><slot /></section>',
  },
  DataTable: {
    name: 'NDataTable',
    props: ['columns', 'data', 'pagination', 'bordered', 'loading'],
    template: '<div class="table-stub"><slot name="empty" /></div>',
  },
  Input: {
    name: 'NInput',
    props: ['value'],
    emits: ['update:value'],
    template:
      '<input :value="value" @input="$emit(\'update:value\', $event.target.value)" />',
  },
  Select: {
    name: 'NSelect',
    props: ['value'],
    emits: ['update:value'],
    template: '<div class="select-stub" />',
  },
  Checkbox: {
    name: 'NCheckbox',
    props: ['checked'],
    emits: ['update:checked'],
    template: '<label class="checkbox-stub"><slot /></label>',
  },
  Button: {
    name: 'NButton',
    props: ['disabled', 'loading'],
    emits: ['click'],
    template:
      '<button :disabled="disabled" @click="$emit(\'click\')"><slot name="icon" /><slot /></button>',
  },
  MemoryFormModal: { name: 'MemoryFormModal', template: '<div />' },
  MemoryDetailDrawer: {
    name: 'MemoryDetailDrawer',
    template: '<div />',
  },
};

function memory(overrides: Partial<MemoryDocument> = {}): MemoryDocument {
  return {
    active_version: 1,
    chunk_count: 4,
    content: '# MinIO 集群\n生产环境扩容步骤与注意事项。',
    created_at: '2026-12-01T08:00:00Z',
    editing_by: null,
    editing_by_user_id: null,
    error_message: '',
    id: 19,
    is_editing: false,
    owner_user: 1,
    owner_username: 'admin',
    platform: 'minio-prod',
    scope: 'global',
    tags: ['minio', 's3', '存储', '高可用', '扩容'],
    title: 'MinIO 运维手册',
    updated_at: '2026-12-02T08:00:00Z',
    vectorization_status: 'ready',
    version: 2,
    ...overrides,
  };
}

async function settle() {
  await flushPromises();
  await flushPromises();
}

function findButton(wrapper: ReturnType<typeof mount>, text: string) {
  const button = wrapper
    .findAll('button')
    .find((item) => item.text().includes(text));
  expect(button, `button containing ${text}`).toBeDefined();
  return button!;
}

describe('shared memory view', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.getMemoriesApi.mockResolvedValue({
      items: [memory()],
      total: 1,
      page: 1,
      page_size: 20,
    });
  });

  it('wraps filters and bordered table in one card with a count tag', async () => {
    const wrapper = mount(MemoryView, {
      global: { stubs },
    });
    await settle();

    const cards = wrapper.findAll('.card-stub');
    expect(cards).toHaveLength(1);
    expect(cards[0]!.find('.table-stub').exists()).toBe(true);
    expect(cards[0]!.find('header').text()).toContain('page.memory.listTitle');
    expect(cards[0]!.find('header').text()).toContain('1');

    const table = wrapper.findComponent({ name: 'NDataTable' });
    expect(table.props('bordered')).toBe(true);
    expect(table.props('data')).toHaveLength(1);
  });

  it('renders excerpt, collapsed tags, owner info and non-wrapping actions', async () => {
    const wrapper = mount(MemoryView, {
      global: { stubs },
    });
    await settle();

    const columns = wrapper
      .findComponent({ name: 'NDataTable' })
      .props('columns') as Array<{
      key: string;
      render: (row: MemoryDocument) => unknown;
    }>;
    const renderCell = (key: string, row: MemoryDocument) => {
      const col = columns.find((item) => item.key === key)!;
      return mount(
        { render: () => col.render(row) as never },
        { global: { stubs } },
      );
    };

    const row = memory({
      is_editing: true,
      editing_by: 'bob',
      content: '## 背景\n先备份数据，再执行 `mc admin heal` 修复。',
    });
    const title = renderCell('title', row);
    expect(title.text()).toContain('MinIO 运维手册');
    expect(title.text()).toContain('背景 先备份数据，再执行');
    expect(title.text()).not.toContain('##');
    expect(title.text()).toContain('page.memory.editingBadge');

    const tags = renderCell('tags', row);
    expect(tags.text()).toContain('minio');
    expect(tags.text()).toContain('存储');
    expect(tags.text()).not.toContain('高可用');
    expect(tags.text()).toContain('+2');

    const platform = renderCell('platform', row);
    expect(platform.text()).toContain('minio-prod');
    expect(platform.text()).toContain('admin');

    const actions = renderCell('actions', row);
    const container = actions.find('.flex-nowrap');
    expect(container.exists()).toBe(true);
    expect(container.findAll('button')).toHaveLength(4);
  });

  it('resets active filters back to first page', async () => {
    const wrapper = mount(MemoryView, {
      global: { stubs },
    });
    await settle();

    const keywordInput = wrapper.find('input');
    await keywordInput.setValue('MinIO');
    await findButton(wrapper, 'page.memory.search').trigger('click');
    await settle();

    expect(api.getMemoriesApi).toHaveBeenLastCalledWith(
      expect.objectContaining({ keyword: 'MinIO', page: 1 }),
    );

    await findButton(wrapper, 'page.memory.resetFilters').trigger('click');
    await settle();

    expect((wrapper.find('input').element as HTMLInputElement).value).toBe('');
    expect(api.getMemoriesApi).toHaveBeenLastCalledWith(
      expect.objectContaining({
        keyword: undefined,
        mine: undefined,
        tag: undefined,
        platform: undefined,
        vectorization_status: undefined,
        page: 1,
      }),
    );
  });
});
