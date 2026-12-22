import { beforeEach, describe, expect, it, vi } from 'vitest';

import type { CodeReviewRun, CodeReviewRunResult } from '#/api/ai-review';

import {
  getCodeReviewRunResultApi,
  getCodeReviewRunsApi,
} from '#/api/ai-review';

const requestClient = vi.hoisted(() => ({
  get: vi.fn(),
}));

vi.mock('#/api/request', () => ({ requestClient }));

beforeEach(() => {
  vi.clearAllMocks();
});

describe('AI Code Review API', () => {
  it('请求任务列表并直接返回解包后的数据', async () => {
    const runs: CodeReviewRun[] = [
      {
        created_at: '2026-12-17T02:00:00Z',
        error_message: '',
        finished_at: null,
        id: 1,
        started_at: null,
        status: 'PENDING',
        updated_at: '2026-12-17T02:00:00Z',
      },
    ];
    requestClient.get.mockResolvedValue(runs);

    await expect(getCodeReviewRunsApi()).resolves.toEqual(runs);
    expect(requestClient.get).toHaveBeenCalledWith('/ai-review/runs/');
  });

  it('按任务 ID 请求评审结果并返回解包后的数据', async () => {
    const result: CodeReviewRunResult = {
      findings: [
        {
          file_path: 'src/example.ts',
          line_end: 12,
          line_start: 10,
          message: 'Example finding',
          severity: 'WARNING',
          suggestion: 'Example suggestion',
        },
      ],
      finished_at: '2026-12-17T02:05:00Z',
      id: 1,
      status: 'SUCCEEDED',
      summary: 'Review summary',
      suggestions: 'Review suggestions',
    };
    requestClient.get.mockResolvedValue(result);

    await expect(getCodeReviewRunResultApi(1)).resolves.toEqual(result);
    expect(requestClient.get).toHaveBeenCalledWith('/ai-review/runs/1/result/');
  });
});
