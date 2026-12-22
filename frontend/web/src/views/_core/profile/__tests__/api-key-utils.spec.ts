import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { describe, expect, it } from 'vitest';

import {
  formatExpiryDate,
  formatShortDateTime,
  getApiKeyDisplayStatus,
  isFutureTimestamp,
  timestampToIso,
} from '../api-key-utils';

const baseRow = {
  expiry_date: '2027-01-01T00:00:00Z' as null | string,
  is_active: true,
  is_usable: true,
};

describe('api-key-utils', () => {
  it('状态优先级：可用 > 手动停用 > 已过期 > 其他不可用', () => {
    const now = Date.parse('2026-12-22T00:00:00Z');
    expect(getApiKeyDisplayStatus(baseRow, now)).toBe('active');
    expect(
      getApiKeyDisplayStatus(
        { ...baseRow, expiry_date: null, is_usable: true },
        now,
      ),
    ).toBe('active');
    // 手动停用即使已过期也优先展示已停用
    expect(
      getApiKeyDisplayStatus(
        {
          expiry_date: '2026-12-01T00:00:00Z',
          is_active: false,
          is_usable: false,
        },
        now,
      ),
    ).toBe('disabled');
    expect(
      getApiKeyDisplayStatus(
        {
          expiry_date: '2026-12-21T00:00:00Z',
          is_active: true,
          is_usable: false,
        },
        now,
      ),
    ).toBe('expired');
    // 开关开着、未过期但 is_usable=false（如绑定用户被停用）
    expect(getApiKeyDisplayStatus({ ...baseRow, is_usable: false }, now)).toBe(
      'unavailable',
    );
  });

  it('时间与过期时间格式化为单行短格式', () => {
    const localIso = new Date(2026, 11, 5, 9, 7).toISOString();
    expect(formatShortDateTime(localIso)).toBe('12-05 09:07');
    expect(formatShortDateTime('not-a-date')).toBe('—');
    expect(formatExpiryDate(null, '永不过期')).toBe('永不过期');
    expect(formatExpiryDate(localIso, '永不过期')).toBe('12-05 09:07');
  });

  it('时间戳转 ISO 与未来时间校验', () => {
    expect(timestampToIso(null)).toBeNull();
    expect(timestampToIso(Date.UTC(2027, 0, 1, 0, 0))).toBe(
      '2027-01-01T00:00:00.000Z',
    );
    expect(isFutureTimestamp(null)).toBe(false);
    expect(isFutureTimestamp(undefined)).toBe(false);
    expect(isFutureTimestamp(Date.now() - 1000)).toBe(false);
    expect(isFutureTimestamp(Date.now() + 60_000)).toBe(true);
  });

  it('中英文 page.json 的 profileApiKey 键集合完全一致', () => {
    function readKeys(locale: string) {
      const filePath = resolve(
        process.cwd(),
        `web/src/locales/langs/${locale}/page.json`,
      );
      const data = JSON.parse(readFileSync(filePath, 'utf8'));
      return flattenKeys(data.profileApiKey).sort();
    }

    function flattenKeys(obj: Record<string, unknown>, prefix = ''): string[] {
      return Object.entries(obj).flatMap(([key, value]) => {
        const path = prefix ? `${prefix}.${key}` : key;
        return value && typeof value === 'object' && !Array.isArray(value)
          ? flattenKeys(value as Record<string, unknown>, path)
          : [path];
      });
    }

    expect(readKeys('zh-CN')).toEqual(readKeys('en-US'));
  });
});
