import type { CodeReviewRun, CodeReviewRunResult } from '#/api/ai-review';

import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import AiCodeReview from '../index.vue';

const api = vi.hoisted(() => ({
  getCodeReviewRunResultApi: vi.fn(),
  getCodeReviewRunsApi: vi.fn(),
}));
const userState = vi.hoisted(() => ({
  roles: ['super'] as string[],
}));

vi.mock('@vben/stores', () => ({
  useUserStore: () => ({
    userInfo: { roles: userState.roles },
    userRoles: userState.roles,
  }),
}));
vi.mock('#/api/ai-review', () => api);
vi.mock('#/locales', () => ({ $t: (key: string) => key }));

enableAutoUnmount(afterEach);

const interactionStubs = {
  Alert: { name: 'NAlert', template: '<div><slot /></div>' },
  Card: {
    name: 'NCard',
    template:
      '<div><slot name="header" /><slot name="header-extra" /><slot /></div>',
  },
  CodeReviewResultModal: {
    name: 'CodeReviewResultModal',
    props: {
      loadFailed: Boolean,
      loading: Boolean,
      result: Object,
      runId: Number,
      show: Boolean,
    },
    template: '<div />',
  },
  CodeReviewRunTable: {
    name: 'CodeReviewRunTable',
    props: { loading: Boolean, runs: Array },
    template: '<div />',
  },
  ReviewConfigModal: {
    name: 'ReviewConfigModal',
    props: { show: Boolean },
    emits: ['update:show'],
    template: '<div />',
  },
};

function createRun(overrides: Partial<CodeReviewRun> = {}): CodeReviewRun {
  return {
    created_at: '2026-12-17T02:00:00Z',
    error_message: '',
    finished_at: null,
    id: 1,
    started_at: null,
    status: 'PENDING',
    updated_at: '2026-12-17T02:00:00Z',
    ...overrides,
  };
}

function createResult(
  overrides: Partial<CodeReviewRunResult> = {},
): CodeReviewRunResult {
  return {
    findings: [],
    finished_at: '2026-12-17T02:05:00Z',
    id: 1,
    status: 'SUCCEEDED',
    summary: 'Review summary',
    suggestions: 'Review suggestions',
    ...overrides,
  };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((promiseResolve, promiseReject) => {
    resolve = promiseResolve;
    reject = promiseReject;
  });
  return { promise, reject, resolve };
}

async function settle() {
  await flushPromises();
  await flushPromises();
}

async function advance(milliseconds: number) {
  await vi.advanceTimersByTimeAsync(milliseconds);
  await settle();
}

function mountPage() {
  return mount(AiCodeReview, {
    global: { stubs: interactionStubs },
  });
}

function runTable(wrapper: ReturnType<typeof mountPage>) {
  return wrapper.findComponent({ name: 'CodeReviewRunTable' });
}

function resultModal(wrapper: ReturnType<typeof mountPage>) {
  return wrapper.findComponent({ name: 'CodeReviewResultModal' });
}

function tableData(wrapper: ReturnType<typeof mountPage>) {
  return runTable(wrapper).props('runs') as CodeReviewRun[];
}

function setVisibility(value: 'hidden' | 'visible') {
  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    value,
  });
  document.dispatchEvent(new Event('visibilitychange'));
}

beforeEach(() => {
  vi.clearAllMocks();
  userState.roles = ['super'];
  api.getCodeReviewRunResultApi.mockResolvedValue(createResult());
  api.getCodeReviewRunsApi.mockResolvedValue([]);
});

afterEach(() => {
  vi.useRealTimers();
  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    value: 'visible',
  });
});

describe('AI Code Review 只读任务列表', () => {
  it('首次加载后每五秒刷新完整任务列表', async () => {
    vi.useFakeTimers();
    api.getCodeReviewRunsApi
      .mockResolvedValueOnce([createRun()])
      .mockResolvedValueOnce([
        createRun({ status: 'RUNNING' }),
        createRun({ id: 2, status: 'SUCCEEDED' }),
      ]);
    const wrapper = mountPage();
    await settle();

    expect(api.getCodeReviewRunsApi).toHaveBeenCalledTimes(1);
    expect(tableData(wrapper).map((item) => item.status)).toEqual(['PENDING']);
    expect(runTable(wrapper).props('loading')).toBe(false);
    expect(vi.getTimerCount()).toBe(1);

    await advance(5000);
    expect(api.getCodeReviewRunsApi).toHaveBeenCalledTimes(2);
    expect(tableData(wrapper).map((item) => item.status)).toEqual([
      'RUNNING',
      'SUCCEEDED',
    ]);
    expect(runTable(wrapper).find('button').exists()).toBe(false);
  });

  it('首次请求期间显示 loading，空列表请求期间不反复闪烁', async () => {
    vi.useFakeTimers();
    const first = deferred<CodeReviewRun[]>();
    api.getCodeReviewRunsApi.mockImplementationOnce(() => first.promise);
    const wrapper = mountPage();
    await settle();

    expect(runTable(wrapper).props('loading')).toBe(true);
    first.resolve([]);
    await settle();
    expect(runTable(wrapper).props('loading')).toBe(false);
    expect(tableData(wrapper)).toEqual([]);

    const second = deferred<CodeReviewRun[]>();
    api.getCodeReviewRunsApi.mockImplementationOnce(() => second.promise);
    await advance(5000);
    expect(runTable(wrapper).props('loading')).toBe(false);
    second.resolve([]);
    await settle();
  });

  it('刷新失败时保留旧数据，后续轮询成功后清除错误', async () => {
    vi.useFakeTimers();
    api.getCodeReviewRunsApi
      .mockResolvedValueOnce([createRun({ status: 'RUNNING' })])
      .mockRejectedValueOnce(new Error('Request failed'));
    const wrapper = mountPage();
    await settle();

    await advance(5000);
    expect(tableData(wrapper).map((item) => item.status)).toEqual(['RUNNING']);
    expect(wrapper.findComponent({ name: 'NAlert' }).exists()).toBe(true);

    api.getCodeReviewRunsApi.mockResolvedValueOnce([
      createRun({ status: 'SUCCEEDED' }),
    ]);
    await advance(5000);
    expect(tableData(wrapper).map((item) => item.status)).toEqual([
      'SUCCEEDED',
    ]);
    expect(wrapper.findComponent({ name: 'NAlert' }).exists()).toBe(false);
  });

  it('慢请求期间跳过重叠轮询，完成后恢复下一次请求', async () => {
    vi.useFakeTimers();
    mountPage();
    await settle();
    const slow = deferred<CodeReviewRun[]>();
    api.getCodeReviewRunsApi.mockImplementationOnce(() => slow.promise);

    await advance(5000);
    expect(api.getCodeReviewRunsApi).toHaveBeenCalledTimes(2);
    await advance(10_000);
    expect(api.getCodeReviewRunsApi).toHaveBeenCalledTimes(2);

    slow.resolve([createRun({ status: 'RUNNING' })]);
    await settle();
    await advance(5000);
    expect(api.getCodeReviewRunsApi).toHaveBeenCalledTimes(3);
  });

  it('浏览器隐藏时暂停，可见时立即刷新，卸载后清理定时器', async () => {
    vi.useFakeTimers();
    const wrapper = mountPage();
    await settle();
    expect(vi.getTimerCount()).toBe(1);

    setVisibility('hidden');
    await settle();
    expect(vi.getTimerCount()).toBe(0);
    await advance(5000);
    expect(api.getCodeReviewRunsApi).toHaveBeenCalledTimes(1);

    setVisibility('visible');
    await settle();
    expect(api.getCodeReviewRunsApi).toHaveBeenCalledTimes(2);
    expect(vi.getTimerCount()).toBe(1);

    wrapper.unmount();
    expect(vi.getTimerCount()).toBe(0);
    await advance(10_000);
    expect(api.getCodeReviewRunsApi).toHaveBeenCalledTimes(2);
  });

  it('点击评审配置按钮打开配置弹窗并支持关闭', async () => {
    const wrapper = mountPage();
    await settle();

    const modal = () => wrapper.findComponent({ name: 'ReviewConfigModal' });
    expect(modal().props('show')).toBe(false);

    await wrapper.find('button').trigger('click');
    expect(modal().props('show')).toBe(true);

    modal().vm.$emit('update:show', false);
    await settle();
    expect(modal().props('show')).toBe(false);
  });

  it('非超管不显示评审配置按钮且不挂载配置弹窗', async () => {
    userState.roles = ['user'];
    const wrapper = mountPage();
    await settle();

    expect(wrapper.find('button').exists()).toBe(false);
    expect(wrapper.text()).not.toContain(
      'page.aiCodeReviewPage.reviewConfig.title',
    );
    expect(
      wrapper.findComponent({ name: 'ReviewConfigModal' }).exists(),
    ).toBe(false);
  });

  it('查看成功任务结果，关闭弹窗后清理当前结果', async () => {
    vi.useFakeTimers();
    const run = createRun({ status: 'SUCCEEDED' });
    api.getCodeReviewRunsApi.mockResolvedValue([run]);
    const resultRequest = deferred<CodeReviewRunResult>();
    api.getCodeReviewRunResultApi.mockImplementationOnce(
      () => resultRequest.promise,
    );
    const wrapper = mountPage();
    await settle();

    runTable(wrapper).vm.$emit('view-result', run);
    await settle();
    expect(api.getCodeReviewRunResultApi).toHaveBeenCalledWith(1);
    expect(resultModal(wrapper).props('show')).toBe(true);
    expect(resultModal(wrapper).props('loading')).toBe(true);

    const result = createResult();
    resultRequest.resolve(result);
    await settle();
    expect(resultModal(wrapper).props('loading')).toBe(false);
    expect(resultModal(wrapper).props('result')).toEqual(result);
    expect(resultModal(wrapper).props('runId')).toBe(1);

    resultModal(wrapper).vm.$emit('update:show', false);
    await settle();
    expect(resultModal(wrapper).props('show')).toBe(false);
    expect(resultModal(wrapper).props('result')).toBeNull();
    expect(resultModal(wrapper).props('runId')).toBeNull();
  });

  it('结果请求失败显示弹窗错误，关闭后忽略未完成的旧响应', async () => {
    vi.useFakeTimers();
    const run = createRun({ status: 'SUCCEEDED' });
    api.getCodeReviewRunsApi.mockResolvedValue([run]);
    api.getCodeReviewRunResultApi.mockRejectedValueOnce(
      new Error('Request failed'),
    );
    const wrapper = mountPage();
    await settle();

    runTable(wrapper).vm.$emit('view-result', run);
    await settle();
    expect(resultModal(wrapper).props('loadFailed')).toBe(true);
    expect(resultModal(wrapper).props('loading')).toBe(false);

    resultModal(wrapper).vm.$emit('update:show', false);
    const slow = deferred<CodeReviewRunResult>();
    api.getCodeReviewRunResultApi.mockImplementationOnce(() => slow.promise);
    runTable(wrapper).vm.$emit('view-result', run);
    await settle();
    resultModal(wrapper).vm.$emit('update:show', false);
    slow.resolve(createResult());
    await settle();

    expect(resultModal(wrapper).props('show')).toBe(false);
    expect(resultModal(wrapper).props('result')).toBeNull();
    expect(resultModal(wrapper).props('loading')).toBe(false);
  });
});
