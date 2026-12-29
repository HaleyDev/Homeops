import { describe, expect, it } from 'vitest';

import { getMemoryExcerpt, splitVisibleTags } from '../memory-utils';

describe('memory-utils', () => {
  it('builds a plain-text excerpt without markdown syntax or link urls', () => {
    const content = [
      '# MinIO 部署手册',
      '',
      '> 背景：**生产集群**扩容',
      '参考 [官方文档](https://example.com/docs) 与 `mc admin heal`。',
      '```bash',
      'docker compose up -d --secret token123',
      '```',
    ].join('\n');

    const excerpt = getMemoryExcerpt(content);

    expect(excerpt.startsWith('背景')).toBe(true);
    expect(excerpt).not.toContain('MinIO 部署手册');
    expect(excerpt).toContain('官方文档');
    expect(excerpt).toContain('mc admin heal');
    expect(excerpt).not.toContain('https://example.com');
    expect(excerpt).not.toContain('```');
    expect(excerpt).not.toContain('#');
    expect(excerpt).not.toContain('**');
    expect(excerpt).not.toContain('docker compose up');
  });

  it('truncates long excerpts to maxLength with ellipsis', () => {
    const excerpt = getMemoryExcerpt('运维经验'.repeat(100), 20);
    expect(excerpt.endsWith('…')).toBe(true);
    expect(excerpt.length).toBeLessThanOrEqual(21);
  });

  it('splits tags into visible and hidden groups', () => {
    expect(splitVisibleTags(['a', 'b', 'c', 'd', 'e'])).toEqual({
      visible: ['a', 'b', 'c'],
      hidden: ['d', 'e'],
    });
    expect(splitVisibleTags(['a'])).toEqual({ visible: ['a'], hidden: [] });
  });
});
