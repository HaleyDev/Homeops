import type { CodeReviewFinding, CodeReviewRunResult } from '#/api/ai-review';

import { enableAutoUnmount, mount } from '@vue/test-utils';

import { afterEach, describe, expect, it, vi } from 'vitest';

import CodeReviewResultModal from '../code-review-result-modal.vue';

vi.mock('#/locales', () => ({
  $t: (key: string) => key,
}));

enableAutoUnmount(afterEach);

const stubs = {
  Alert: { name: 'NAlert', template: '<div><slot /></div>' },
  Empty: { name: 'NEmpty', template: '<div class="empty-stub" />' },
  Modal: {
    name: 'NModal',
    props: { show: Boolean },
    template: '<div v-if="show" class="modal-stub"><slot /></div>',
  },
  Spin: { name: 'NSpin', template: '<div><slot /></div>' },
  Tag: {
    name: 'NTag',
    props: { type: String },
    template: '<span class="tag-stub" :data-type="type"><slot /></span>',
  },
};

function makeResult(findings: CodeReviewFinding[]): CodeReviewRunResult {
  return {
    id: 1,
    status: 'SUCCEEDED',
    summary: '总结',
    suggestions: '建议',
    findings,
    finished_at: '2027-01-02T00:00:00Z',
  };
}

describe('code-review-result-modal severity highlight', () => {
  it('标记 high/critical 为红色并排在前面，标题旁展示级别计数', () => {
    const wrapper = mount(CodeReviewResultModal, {
      props: {
        show: true,
        loading: false,
        loadFailed: false,
        runId: 1,
        result: makeResult([
          { file_path: 'src/low.py', severity: 'low', message: 'low issue' },
          { file_path: 'src/high.py', severity: 'high', message: 'high issue' },
          {
            file_path: 'src/medium.py',
            severity: 'medium',
            message: 'medium issue',
          },
          { file_path: 'src/high2.py', severity: 'HIGH', message: 'high issue 2' },
        ]),
      },
      global: { stubs },
    });

    const cards = wrapper.findAll('article');
    expect(cards).toHaveLength(4);
    // 高危/严重排在最前且带红色高亮样式
    expect(cards[0]!.attributes('data-severity')).toBe('high');
    expect(cards[0]!.text()).toContain('high issue');
    expect(cards[0]!.classes()).toContain('border-l-red-500');
    expect(cards[0]!.classes()).toContain('bg-red-500/5');
    expect(cards[0]!.find('.tag-stub').attributes('data-type')).toBe('error');
    expect(cards[0]!.text()).toContain('page.aiCodeReviewPage.severity.high');

    expect(cards[1]!.attributes('data-severity')).toBe('high');
    expect(cards[1]!.text()).toContain('high issue 2');
    expect(cards[1]!.classes()).toContain('border-l-red-500');

    // medium / low 保持普通描边，用 warning / info 标签区分
    expect(cards[2]!.attributes('data-severity')).toBe('medium');
    expect(cards[2]!.classes()).not.toContain('bg-red-500/5');
    expect(cards[2]!.find('.tag-stub').attributes('data-type')).toBe('warning');

    expect(cards[3]!.attributes('data-severity')).toBe('low');
    expect(cards[3]!.classes()).not.toContain('bg-red-500/5');
    expect(cards[3]!.find('.tag-stub').attributes('data-type')).toBe('info');

    // 顶部计数摘要只展示非零级别
    const summaryTags = wrapper
      .find('[data-testid="finding-severity-summary"]')
      .findAll('.tag-stub');
    expect(summaryTags).toHaveLength(3);
    expect(summaryTags[0]!.attributes('data-severity')).toBe('high');
    expect(summaryTags[0]!.attributes('data-type')).toBe('error');
    expect(summaryTags[0]!.text()).toContain('2');
  });

  it('没有 high/critical 时不渲染红色计数摘要', () => {
    const wrapper = mount(CodeReviewResultModal, {
      props: {
        show: true,
        loading: false,
        loadFailed: false,
        runId: 1,
        result: makeResult([
          { file_path: 'src/a.py', severity: 'medium', message: 'm' },
        ]),
      },
      global: { stubs },
    });

    expect(wrapper.find('article').classes()).not.toContain('bg-red-500/5');
    expect(
      wrapper.find('[data-testid="finding-severity-summary"] .tag-stub').attributes('data-type'),
    ).toBe('warning');
  });
});
