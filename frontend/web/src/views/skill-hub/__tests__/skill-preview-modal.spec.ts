import type { Skill } from '#/api/skill-hub';

import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import SkillPreviewModal from '../components/skill-preview-modal.vue';

const api = vi.hoisted(() => ({
  getPublishedSkillMarkdownApi: vi.fn(),
}));

vi.mock('#/api/skill-hub', () => api);

enableAutoUnmount(afterEach);

const stubs = {
  Alert: {
    name: 'NAlert',
    template: '<div><slot /></div>',
  },
  Button: {
    name: 'NButton',
    emits: ['click'],
    template: '<button @click="$emit(\'click\')"><slot /></button>',
  },
  Empty: {
    name: 'NEmpty',
    props: { description: String },
    template: '<div>{{ description }}</div>',
  },
  Modal: {
    name: 'NModal',
    props: { show: Boolean },
    template: '<div v-if="show"><slot /></div>',
  },
  Spin: {
    name: 'NSpin',
    props: { show: Boolean },
    template: '<div><slot /></div>',
  },
  Tag: {
    name: 'NTag',
    template: '<span><slot /></span>',
  },
};

function skill(overrides: Partial<Skill> = {}): Skill {
  return {
    can_manage: true,
    created_at: '2026-11-29T00:00:00Z',
    current_version: 'v1',
    description: '演示说明',
    download_path: '/api/skill-hub/skills/demo-skill/download/',
    file_count: 1,
    id: 1,
    name: 'demo-skill',
    owner: { id: 1, username: 'owner' },
    sha256: 'a'.repeat(64),
    size_bytes: 100,
    source_type: 'skill_md',
    status: 'ready',
    tags: [],
    updated_at: '2026-11-29T00:00:00Z',
    version_count: 1,
    ...overrides,
  };
}

function mountPreview(current: Skill | null = skill()) {
  return mount(SkillPreviewModal, {
    global: { stubs },
    props: { show: true, skill: current },
  });
}

beforeEach(() => {
  vi.clearAllMocks();
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe('Skill 发布版本文档预览', () => {
  it('渲染 Markdown 并转义文档中的原始 HTML', async () => {
    api.getPublishedSkillMarkdownApi.mockResolvedValue(
      '---\nname: codegen-doc\ndescription: 基于当前项目生成各类文档\n---\n# 使用说明\n\n**重点内容**\n\n<script>alert(1)</script>',
    );
    const wrapper = mountPreview();
    await flushPromises();
    await flushPromises();

    expect(api.getPublishedSkillMarkdownApi).toHaveBeenCalledWith('demo-skill');
    expect(wrapper.find('article h1').text()).toBe('使用说明');
    expect(wrapper.find('article strong').text()).toBe('重点内容');
    expect(wrapper.text()).not.toContain('name: codegen-doc');
    expect(wrapper.text()).not.toContain('description:');
    expect(wrapper.find('article script').exists()).toBe(false);
    expect(wrapper.text()).toContain('<script>alert(1)</script>');
  });

  it('加载失败后可以重新加载', async () => {
    api.getPublishedSkillMarkdownApi
      .mockRejectedValueOnce(new Error('network error'))
      .mockResolvedValueOnce('# 重试成功');
    const wrapper = mountPreview();
    await flushPromises();
    await flushPromises();

    expect(wrapper.text()).toContain('文档加载失败，请稍后重试');
    await wrapper.find('button').trigger('click');
    await flushPromises();
    await flushPromises();

    expect(api.getPublishedSkillMarkdownApi).toHaveBeenCalledTimes(2);
    expect(wrapper.find('article h1').text()).toBe('重试成功');
  });

  it('没有发布版本时不请求文档', async () => {
    const wrapper = mountPreview(
      skill({ current_version: null, status: 'empty' }),
    );
    await flushPromises();

    expect(api.getPublishedSkillMarkdownApi).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('当前没有可预览的发布版本');
  });
});
