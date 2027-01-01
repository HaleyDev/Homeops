import type { CodeReviewConfigEntry } from '#/api/ai-review';
import type { Skill } from '#/api/skill-hub';

import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { message } from '#/adapter/naive';

import ReviewConfigModal from '../review-config-modal.vue';

const api = vi.hoisted(() => ({
  createConfigEntryApi: vi.fn(),
  deleteConfigEntryApi: vi.fn(),
  getConfigEntriesApi: vi.fn(),
  getSkillsApi: vi.fn(),
}));

vi.mock('#/api/ai-review', () => ({
  createConfigEntryApi: api.createConfigEntryApi,
  deleteConfigEntryApi: api.deleteConfigEntryApi,
  getConfigEntriesApi: api.getConfigEntriesApi,
}));
vi.mock('#/api/skill-hub', () => ({
  getSkillsApi: api.getSkillsApi,
}));
vi.mock('#/adapter/naive', () => ({
  message: { error: vi.fn(), success: vi.fn() },
}));
vi.mock('#/locales', () => ({ $t: (key: string) => key }));

enableAutoUnmount(afterEach);

const stubs = {
  Alert: { name: 'NAlert', template: '<div class="alert-stub"><slot /></div>' },
  Button: {
    name: 'NButton',
    props: { disabled: Boolean, loading: Boolean },
    emits: ['click'],
    template:
      '<button class="button-stub" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>',
  },
  DataTable: {
    name: 'NDataTable',
    props: { columns: Array, data: Array, loading: Boolean },
    template: '<div class="table-stub" />',
  },
  Empty: { name: 'NEmpty', template: '<div />' },
  Modal: {
    name: 'NModal',
    props: { show: Boolean },
    emits: ['update:show'],
    template: '<div v-if="show" class="modal-stub"><slot /></div>',
  },
  Popconfirm: { name: 'NPopconfirm', template: '<div />' },
  Select: {
    name: 'NSelect',
    props: ['disabled', 'options', 'placeholder', 'value'],
    emits: ['update:value'],
    template: '<div class="select-stub" />',
  },
};

function createConfig(skillName: string, id = 1): CodeReviewConfigEntry {
  return {
    created_at: '2027-01-01T00:00:00Z',
    current_version: 'v1',
    description: `${skillName} desc`,
    id,
    skill_name: skillName,
  };
}

function createSkill(name: string, currentVersion: null | string): Skill {
  return {
    can_manage: true,
    created_at: '2027-01-01T00:00:00Z',
    current_version: currentVersion,
    description: '',
    download_path: currentVersion ? `/download/${name}` : null,
    file_count: 1,
    id: name,
    kind: 'custom',
    name,
    owner: null,
    sha256: '',
    size_bytes: 100,
    source_type: 'skill_md',
    status: currentVersion ? 'ready' : 'empty',
    tags: [],
    updated_at: '2027-01-01T00:00:00Z',
    version_count: currentVersion ? 1 : 0,
  };
}

function skillList(items: Skill[]) {
  return { items, page: 1, page_size: 100, total: items.length };
}

function mountModal(show = true) {
  return mount(ReviewConfigModal, {
    props: { show },
    global: { stubs },
  });
}

function tableProps(wrapper: ReturnType<typeof mountModal>) {
  const table = wrapper.findComponent({ name: 'NDataTable' });
  return {
    columns: table.props('columns') as Array<{
      key: string;
      render?: (row: CodeReviewConfigEntry) => any;
    }>,
    rows: table.props('data') as CodeReviewConfigEntry[],
  };
}

function selectStub(wrapper: ReturnType<typeof mountModal>) {
  return wrapper.findComponent({ name: 'NSelect' });
}

function addButton(wrapper: ReturnType<typeof mountModal>) {
  return wrapper.find('button.button-stub');
}

beforeEach(() => {
  vi.clearAllMocks();
  api.getConfigEntriesApi.mockResolvedValue([]);
  api.getSkillsApi.mockResolvedValue(skillList([]));
  api.createConfigEntryApi.mockImplementation((name: string) =>
    Promise.resolve(createConfig(name, 99)),
  );
  api.deleteConfigEntryApi.mockResolvedValue(undefined);
});

describe('Code Review 评审配置弹窗', () => {
  it('默认关闭时不请求接口，打开与再次打开时重新拉取最新配置', async () => {
    const wrapper = mountModal(false);
    await flushPromises();
    expect(api.getConfigEntriesApi).not.toHaveBeenCalled();
    expect(api.getSkillsApi).not.toHaveBeenCalled();

    await wrapper.setProps({ show: true });
    await flushPromises();
    expect(api.getConfigEntriesApi).toHaveBeenCalledTimes(1);
    expect(wrapper.find('.modal-stub').exists()).toBe(true);

    selectStub(wrapper).vm.$emit('update:value', 'draft-choice');
    await wrapper.setProps({ show: false });
    await wrapper.setProps({ show: true });
    await flushPromises();
    expect(api.getConfigEntriesApi).toHaveBeenCalledTimes(2);
    expect(selectStub(wrapper).props('value')).toBeNull();
  });

  it('加载配置列表与 Skill Hub 已发布自定义 Skill，并过滤已配置和未发布项', async () => {
    api.getConfigEntriesApi.mockResolvedValue([createConfig('alpha', 1)]);
    api.getSkillsApi.mockResolvedValue(
      skillList([
        createSkill('alpha', 'v1'),
        createSkill('beta', 'v2'),
        createSkill('draft', null),
      ]),
    );

    const wrapper = mountModal();
    await flushPromises();

    expect(api.getSkillsApi).toHaveBeenCalledWith({
      kind: 'custom',
      page_size: 100,
    });
    expect(selectStub(wrapper).props('options')).toEqual([
      { label: 'beta', value: 'beta' },
    ]);
    expect(tableProps(wrapper).rows.map((row) => row.skill_name)).toEqual([
      'alpha',
    ]);
  });

  it('选择 Skill 后添加成功并刷新列表、清空选择', async () => {
    api.getConfigEntriesApi
      .mockResolvedValueOnce([])
      .mockResolvedValueOnce([createConfig('beta', 2)]);
    api.getSkillsApi.mockResolvedValue(skillList([createSkill('beta', 'v1')]));
    const wrapper = mountModal();
    await flushPromises();

    expect((addButton(wrapper).element as HTMLButtonElement).disabled).toBe(
      true,
    );
    selectStub(wrapper).vm.$emit('update:value', 'beta');
    await flushPromises();
    expect((addButton(wrapper).element as HTMLButtonElement).disabled).toBe(
      false,
    );

    await addButton(wrapper).trigger('click');
    await flushPromises();

    expect(api.createConfigEntryApi).toHaveBeenCalledWith('beta');
    expect(api.getConfigEntriesApi).toHaveBeenCalledTimes(2);
    expect(tableProps(wrapper).rows.map((row) => row.skill_name)).toEqual([
      'beta',
    ]);
    expect(selectStub(wrapper).props('value')).toBeNull();
    expect(message.success).toHaveBeenCalled();
    expect(message.error).not.toHaveBeenCalled();
  });

  it('添加失败时提示错误并保留当前选择', async () => {
    api.createConfigEntryApi.mockRejectedValue(new Error('duplicate'));
    api.getSkillsApi.mockResolvedValue(skillList([createSkill('beta', 'v1')]));
    const wrapper = mountModal();
    await flushPromises();

    selectStub(wrapper).vm.$emit('update:value', 'beta');
    await flushPromises();
    await addButton(wrapper).trigger('click');
    await flushPromises();

    expect(message.error).toHaveBeenCalled();
    expect(message.success).not.toHaveBeenCalled();
    expect(selectStub(wrapper).props('value')).toBe('beta');
    expect(api.getConfigEntriesApi).toHaveBeenCalledTimes(1);
  });

  it('移除操作调用删除接口并在失败时提示错误', async () => {
    const config = createConfig('alpha', 7);
    api.getConfigEntriesApi.mockResolvedValue([config]);
    const wrapper = mountModal();
    await flushPromises();

    const actionColumn = tableProps(wrapper).columns.find(
      (column) => column.key === 'actions',
    );
    const vnode = actionColumn?.render?.(config);
    expect(vnode).toBeTruthy();

    await vnode.props.onPositiveClick();
    await flushPromises();
    expect(api.deleteConfigEntryApi).toHaveBeenCalledWith(7);
    expect(api.getConfigEntriesApi).toHaveBeenCalledTimes(2);
    expect(message.success).toHaveBeenCalled();

    api.deleteConfigEntryApi.mockRejectedValueOnce(new Error('server error'));
    await vnode.props.onPositiveClick();
    await flushPromises();
    expect(message.error).toHaveBeenCalled();
  });

  it('达到 10 个上限时禁用选择和添加并展示提示', async () => {
    api.getConfigEntriesApi.mockResolvedValue(
      Array.from({ length: 10 }, (_, index) =>
        createConfig(`skill-${index}`, index + 1),
      ),
    );
    const wrapper = mountModal();
    await flushPromises();

    expect(selectStub(wrapper).props('disabled')).toBe(true);
    expect((addButton(wrapper).element as HTMLButtonElement).disabled).toBe(
      true,
    );
    expect(wrapper.text()).toContain(
      'page.aiCodeReviewPage.reviewConfig.maxHint',
    );
  });

  it('首次加载失败时展示错误提示', async () => {
    api.getConfigEntriesApi.mockRejectedValue(new Error('network'));
    const wrapper = mountModal();
    await flushPromises();

    expect(wrapper.find('.alert-stub').exists()).toBe(true);
  });
});
