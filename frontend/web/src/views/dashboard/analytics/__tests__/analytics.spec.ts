import type { CodeReviewOverviewStats } from '#/api/system-setting';

import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import AnalyticsView from '../index.vue';

const api = vi.hoisted(() => ({
  getCodeReviewOverviewApi: vi.fn(),
  getKnowledgeOverviewApi: vi.fn(),
  getMCPOverviewApi: vi.fn(),
  getMemoryOverviewApi: vi.fn(),
  getSkillOverviewApi: vi.fn(),
}));

const renderEchartsMock = vi.hoisted(() => vi.fn());

vi.mock('#/api/system-setting', () => api);
vi.mock('@vben/plugins/echarts', () => ({
  EchartsUI: { name: 'EchartsUI', template: '<div class="echarts-stub" />' },
  useEcharts: () => ({ renderEcharts: renderEchartsMock }),
}));
vi.mock('#/locales', () => ({
  $t: (key: string, params?: Record<string, unknown>) =>
    params ? `${key}:${Object.values(params).join(',')}` : key,
}));

enableAutoUnmount(afterEach);

const stubs = {
  NButton: {
    props: ['loading', 'type'],
    emits: ['click'],
    template: '<button @click="$emit(\'click\')"><slot /></button>',
  },
  NButtonGroup: { template: '<div><slot /></div>' },
  NEmpty: {
    props: ['description'],
    template: '<div class="empty-stub">{{ description }}</div>',
  },
  NSpin: { template: '<div class="spin-stub"><slot /></div>' },
};

function buildReviewStats(
  overrides: Partial<CodeReviewOverviewStats> = {},
): CodeReviewOverviewStats {
  return {
    days: 14,
    last_7d_count: 5,
    status_counts: {
      CANCELLED: 1,
      FAILED: 1,
      PENDING: 2,
      RUNNING: 1,
      SUCCEEDED: 8,
    },
    success_rate: 88.9,
    total_count: 13,
    trend: [
      { date: '2027-01-01', failed: 0, succeeded: 3, total: 3 },
      { date: '2027-01-02', failed: 1, succeeded: 2, total: 4 },
    ],
    ...overrides,
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, reject, resolve };
}

beforeEach(() => {
  vi.clearAllMocks();
  api.getSkillOverviewApi.mockResolvedValue({
    builtin_count: 4,
    custom_count: 6,
    published_custom_count: 5,
    total_count: 10,
  });
  api.getMCPOverviewApi.mockResolvedValue({
    domain_count: 2,
    domains: [
      { display_name: 'Memory', domain_key: 'memory', tool_count: 5 },
      { display_name: 'Knowledge', domain_key: 'knowledge', tool_count: 3 },
    ],
    tool_count: 8,
  });
  api.getCodeReviewOverviewApi.mockResolvedValue(buildReviewStats());
  api.getKnowledgeOverviewApi.mockResolvedValue({
    chunk_count: 128,
    document_count: 20,
    knowledge_base_count: 3,
    status_counts: {
      deleting: 0,
      failed: 1,
      processing: 1,
      ready: 16,
      uploaded: 2,
    },
  });
  api.getMemoryOverviewApi.mockResolvedValue({
    chunk_count: 64,
    document_count: 12,
    last_7d_updated_count: 4,
    platform_counts: [
      { count: 8, platform: 'qoder' },
      { count: 4, platform: '' },
    ],
  });
});

describe('概览分析页', () => {
  it('展示 Skill、MCP、知识库、共享记忆和 Code Review 真实指标与图表', async () => {
    const wrapper = mount(AnalyticsView, { global: { stubs } });
    await flushPromises();

    expect(api.getCodeReviewOverviewApi).toHaveBeenCalledWith(14);
    expect(wrapper.find('[data-testid="metric-skill"]').text()).toContain('10');
    expect(wrapper.find('[data-testid="metric-mcp"]').text()).toContain('2');
    expect(wrapper.find('[data-testid="metric-knowledge"]').text()).toContain('3');
    expect(wrapper.find('[data-testid="metric-knowledge"]').text()).toContain('128');
    expect(wrapper.find('[data-testid="metric-memory"]').text()).toContain('12');
    expect(wrapper.find('[data-testid="metric-memory"]').text()).toContain('64');
    expect(
      wrapper.find('[data-testid="metric-review-total"]').text(),
    ).toContain('13');
    expect(
      wrapper.find('[data-testid="metric-review-rate"]').text(),
    ).toContain('88.9%');

    // 6 张分布/趋势图（1 趋势 + 5 分布）全部基于真实数据渲染
    expect(renderEchartsMock.mock.calls.length).toBeGreaterThanOrEqual(6);
    const optionsList = renderEchartsMock.mock.calls.map(
      (call) => call[0] as Record<string, unknown>,
    );
    const trendOption = optionsList.find(
      (item) =>
        Array.isArray(item.series) &&
        item.series.some(
          (s: Record<string, unknown>) => s.type === 'line',
        ),
    ) as undefined | { series: Array<{ data: number[] }>; xAxis: { data: string[] } };
    expect(trendOption?.xAxis.data).toEqual(['2027-01-01', '2027-01-02']);
    expect(trendOption?.series.map((s) => s.data)).toEqual([
      [3, 4],
      [3, 2],
      [0, 1],
    ]);
  });

  it('知识库单独失败时局部重试且不阻塞共享记忆等其他模块', async () => {
    api.getKnowledgeOverviewApi.mockRejectedValueOnce(
      new Error('knowledge unavailable'),
    );
    const wrapper = mount(AnalyticsView, { global: { stubs } });
    await flushPromises();

    expect(wrapper.find('[data-testid="metric-memory"]').text()).toContain('12');
    expect(
      wrapper.find('[data-testid="metric-review-rate"]').text(),
    ).toContain('88.9%');
    const knowledgeCard = wrapper.find('[data-testid="metric-knowledge"]');
    expect(knowledgeCard.text()).toContain(
      'page.dashboard.analyticsPage.loadFailed',
    );
    expect(
      wrapper.find('[data-testid="knowledge-status-card"]').text(),
    ).toContain('page.dashboard.analyticsPage.loadFailed');

    await knowledgeCard.find('button').trigger('click');
    await flushPromises();

    expect(api.getKnowledgeOverviewApi).toHaveBeenCalledTimes(2);
    expect(wrapper.find('[data-testid="metric-knowledge"]').text()).toContain('3');
  });

  it('切换时间范围触发重新请求，慢旧响应不会覆盖新范围数据', async () => {
    const wrapper = mount(AnalyticsView, { global: { stubs } });
    await flushPromises();

    const req7 = deferred<CodeReviewOverviewStats>();
    const req30 = deferred<CodeReviewOverviewStats>();
    api.getCodeReviewOverviewApi
      .mockImplementationOnce(() => req7.promise)
      .mockImplementationOnce(() => req30.promise);

    await wrapper.find('[data-testid="range-7"]').trigger('click');
    await wrapper.find('[data-testid="range-30"]').trigger('click');

    expect(api.getCodeReviewOverviewApi).toHaveBeenNthCalledWith(2, 7);
    expect(api.getCodeReviewOverviewApi).toHaveBeenNthCalledWith(3, 30);

    req30.resolve(
      buildReviewStats({ days: 30, success_rate: 75.5, total_count: 42 }),
    );
    await flushPromises();
    expect(
      wrapper.find('[data-testid="metric-review-total"]').text(),
    ).toContain('42');

    req7.resolve(
      buildReviewStats({ days: 7, success_rate: 10, total_count: 99 }),
    );
    await flushPromises();
    expect(
      wrapper.find('[data-testid="metric-review-total"]').text(),
    ).toContain('42');
    expect(
      wrapper.find('[data-testid="metric-review-total"]').text(),
    ).not.toContain('99');
  });

  it('全部计数为 0 时各分布区域展示空态文案', async () => {
    api.getSkillOverviewApi.mockResolvedValueOnce({
      builtin_count: 0,
      custom_count: 0,
      published_custom_count: 0,
      total_count: 0,
    });
    api.getMCPOverviewApi.mockResolvedValueOnce({
      domain_count: 0,
      domains: [],
      tool_count: 0,
    });
    api.getKnowledgeOverviewApi.mockResolvedValueOnce({
      chunk_count: 0,
      document_count: 0,
      knowledge_base_count: 0,
      status_counts: {
        deleting: 0,
        failed: 0,
        processing: 0,
        ready: 0,
        uploaded: 0,
      },
    });
    api.getMemoryOverviewApi.mockResolvedValueOnce({
      chunk_count: 0,
      document_count: 0,
      last_7d_updated_count: 0,
      platform_counts: [],
    });
    api.getCodeReviewOverviewApi.mockResolvedValueOnce(
      buildReviewStats({
        last_7d_count: 0,
        status_counts: {
          CANCELLED: 0,
          FAILED: 0,
          PENDING: 0,
          RUNNING: 0,
          SUCCEEDED: 0,
        },
        success_rate: 0,
        total_count: 0,
      }),
    );

    const wrapper = mount(AnalyticsView, { global: { stubs } });
    await flushPromises();

    for (const id of [
      'review-status-card',
      'knowledge-status-card',
      'memory-platform-card',
      'skill-composition-card',
      'mcp-tools-card',
    ]) {
      expect(wrapper.find(`[data-testid="${id}"]`).text()).toContain(
        'page.dashboard.analyticsPage.empty',
      );
    }
  });
});
