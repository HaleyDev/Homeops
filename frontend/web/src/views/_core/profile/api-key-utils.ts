import type { UserApiKeyApi } from '#/api/core';

export type ApiKeyDisplayStatus =
  | 'active'
  | 'disabled'
  | 'expired'
  | 'unavailable';

/**
 * 计算表格展示用的状态标签（仅作展示，不参与权限或程序分支判断）
 */
export function getApiKeyDisplayStatus(
  row: Pick<
    UserApiKeyApi.UserApiKey,
    'expiry_date' | 'is_active' | 'is_usable'
  >,
  now: number = Date.now(),
): ApiKeyDisplayStatus {
  if (row.is_usable) return 'active';
  if (!row.is_active) return 'disabled';
  if (
    row.expiry_date &&
    Number.isFinite(new Date(row.expiry_date).getTime()) &&
    new Date(row.expiry_date).getTime() <= now
  ) {
    return 'expired';
  }
  return 'unavailable';
}

/**
 * 短格式时间：MM-DD HH:mm（单行展示）
 */
export function formatShortDateTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return '—';
  const pad = (unit: number) => String(unit).padStart(2, '0');
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function formatExpiryDate(
  value: null | string,
  neverExpiresLabel: string,
): string {
  return value === null ? neverExpiresLabel : formatShortDateTime(value);
}

/**
 * NDatePicker 时间戳（毫秒）转后端 ISO 字符串；空值代表永不过期
 */
export function timestampToIso(value: null | number): null | string {
  return value === null ? null : new Date(value).toISOString();
}

export function isFutureTimestamp(
  value: null | number | undefined,
): value is number {
  return typeof value === 'number' && value > Date.now();
}
