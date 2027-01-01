import { requestClient } from '#/api/request';

export type MemoryVectorizationStatus =
  | 'failed'
  | 'pending'
  | 'processing'
  | 'ready';

export interface MemoryDocument {
  active_version: number;
  chunk_count: number;
  content: string;
  created_at: string;
  editing_by: null | string;
  editing_by_user_id: null | number;
  error_message: string;
  id: number;
  is_editing: boolean;
  owner_user: number;
  owner_username: string;
  platform: string;
  scope: string;
  tags: string[];
  title: string;
  updated_at: string;
  vectorization_status: MemoryVectorizationStatus;
  version: number;
}

export interface MemoryListParams {
  keyword?: string;
  mine?: boolean | string;
  page?: number;
  page_size?: number;
  platform?: string;
  tag?: string;
  vectorization_status?: MemoryVectorizationStatus | '';
}

export interface MemoryListResult {
  items: MemoryDocument[];
  page: number;
  page_size: number;
  total: number;
}

export interface SaveMemoryParams {
  content: string;
  platform?: string;
  tags?: string[];
  title: string;
}

export interface MemoryEditLockResult {
  expires_in: number;
  lock_token: string;
}

export function getMemoriesApi(params: MemoryListParams = {}) {
  return requestClient.get<MemoryListResult>('/memories/', { params });
}

export function getMemoryApi(id: number) {
  return requestClient.get<MemoryDocument>(`/memories/${id}/`);
}

export function createMemoryApi(data: SaveMemoryParams) {
  return requestClient.post<MemoryDocument>('/memories/', data);
}

export function updateMemoryApi(
  id: number,
  data: Partial<SaveMemoryParams> & { lock_token: string },
) {
  return requestClient.request<MemoryDocument>(`/memories/${id}/`, {
    data,
    method: 'PATCH',
  });
}

export function acquireMemoryEditLockApi(id: number) {
  return requestClient.post<MemoryEditLockResult>(
    `/memories/${id}/edit-lock/`,
    {},
  );
}

export function renewMemoryEditLockApi(id: number, lockToken: string) {
  return requestClient.post<{ expires_in: number }>(
    `/memories/${id}/edit-lock/renew/`,
    { lock_token: lockToken },
  );
}

export function releaseMemoryEditLockApi(id: number, lockToken: string) {
  return requestClient.post(`/memories/${id}/edit-lock/release/`, {
    lock_token: lockToken,
  });
}

export function deleteMemoryApi(id: number) {
  return requestClient.delete(`/memories/${id}/`);
}

export function vectorizeMemoryApi(id: number) {
  return requestClient.post<MemoryDocument>(`/memories/${id}/vectorize/`);
}
