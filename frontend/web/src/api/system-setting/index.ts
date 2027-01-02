import { requestClient } from '#/api/request';

export type LLMModelType = 'embedding' | 'text';
export type LLMProviderProtocol = 'anthropic_compatible' | 'openai_compatible';
export type LLMSelectionCategory = 'code' | LLMModelType;

export interface LLMProvider {
  api_key_configured: boolean;
  base_url: string;
  created_at: string;
  extra_config: Record<string, unknown>;
  id: number;
  is_active: boolean;
  name: string;
  protocol: LLMProviderProtocol;
  slug: string;
  updated_at: string;
}

export interface LLMProviderPayload {
  api_key?: string;
  base_url: string;
  clear_api_key?: boolean;
  extra_config: Record<string, unknown>;
  is_active: boolean;
  name: string;
  protocol: LLMProviderProtocol;
  slug: string;
}

export interface LLMModel {
  created_at: string;
  dimensions: null | number;
  display_name: string;
  id: number;
  is_active: boolean;
  model_key: string;
  model_type: LLMModelType;
  parameters: Record<string, unknown>;
  provider: number;
  provider_name: string;
  selection_categories: LLMSelectionCategory[];
  updated_at: string;
}

export interface LLMModelPayload {
  dimensions: null | number;
  display_name: string;
  is_active: boolean;
  model_key: string;
  model_type: LLMModelType;
  parameters: Record<string, unknown>;
  provider: number;
}

export interface LLMSelection {
  category: LLMSelectionCategory;
  label: string;
  model: LLMModel | null;
}

export function getLLMProvidersApi() {
  return requestClient.get<LLMProvider[]>('/system-setting/llm/providers/');
}

export function createLLMProviderApi(data: LLMProviderPayload) {
  return requestClient.post<LLMProvider>(
    '/system-setting/llm/providers/',
    data,
  );
}

export function updateLLMProviderApi(
  id: number,
  data: Partial<LLMProviderPayload>,
) {
  return requestClient.request<LLMProvider>(
    `/system-setting/llm/providers/${id}/`,
    { data, method: 'PATCH' },
  );
}

export function deleteLLMProviderApi(id: number) {
  return requestClient.delete(`/system-setting/llm/providers/${id}/`);
}

export function getLLMModelsApi() {
  return requestClient.get<LLMModel[]>('/system-setting/llm/models/');
}

export function createLLMModelApi(data: LLMModelPayload) {
  return requestClient.post<LLMModel>('/system-setting/llm/models/', data);
}

export function updateLLMModelApi(id: number, data: Partial<LLMModelPayload>) {
  return requestClient.request<LLMModel>(`/system-setting/llm/models/${id}/`, {
    data,
    method: 'PATCH',
  });
}

export function deleteLLMModelApi(id: number) {
  return requestClient.delete(`/system-setting/llm/models/${id}/`);
}

export function getLLMSelectionsApi() {
  return requestClient.get<LLMSelection[]>('/system-setting/llm/selections/');
}

export function selectLLMModelApi(
  category: LLMSelectionCategory,
  modelId: number,
) {
  return requestClient.put<LLMModel>(
    `/system-setting/llm/selections/${category}/`,
    { model_id: modelId },
  );
}

export function clearLLMSelectionApi(category: LLMSelectionCategory) {
  return requestClient.delete(`/system-setting/llm/selections/${category}/`);
}

export interface SkillOverviewStats {
  builtin_count: number;
  custom_count: number;
  published_custom_count: number;
  total_count: number;
}

export interface MCPOverviewDomain {
  display_name: string;
  domain_key: string;
  tool_count: number;
}

export interface MCPOverviewStats {
  domain_count: number;
  domains: MCPOverviewDomain[];
  tool_count: number;
}

export type ReviewTrendDays = 7 | 14 | 30;

export interface CodeReviewTrendItem {
  date: string;
  failed: number;
  succeeded: number;
  total: number;
}

export interface CodeReviewOverviewStats {
  days: number;
  last_7d_count: number;
  status_counts: {
    CANCELLED: number;
    FAILED: number;
    PENDING: number;
    RUNNING: number;
    SUCCEEDED: number;
  };
  success_rate: number;
  total_count: number;
  trend: CodeReviewTrendItem[];
}

export function getSkillOverviewApi() {
  return requestClient.get<SkillOverviewStats>(
    '/system-setting/overview/skills/',
  );
}

export function getMCPOverviewApi() {
  return requestClient.get<MCPOverviewStats>(
    '/system-setting/overview/mcp/',
  );
}

export function getCodeReviewOverviewApi(days: ReviewTrendDays = 14) {
  return requestClient.get<CodeReviewOverviewStats>(
    '/system-setting/overview/code-review/',
    { params: { days } },
  );
}

export interface KnowledgeOverviewStats {
  chunk_count: number;
  document_count: number;
  knowledge_base_count: number;
  status_counts: {
    deleting: number;
    failed: number;
    processing: number;
    ready: number;
    uploaded: number;
  };
}

export interface MemoryPlatformCount {
  count: number;
  platform: string;
}

export interface MemoryOverviewStats {
  chunk_count: number;
  document_count: number;
  last_7d_updated_count: number;
  platform_counts: MemoryPlatformCount[];
}

export function getKnowledgeOverviewApi() {
  return requestClient.get<KnowledgeOverviewStats>(
    '/system-setting/overview/knowledge/',
  );
}

export function getMemoryOverviewApi() {
  return requestClient.get<MemoryOverviewStats>(
    '/system-setting/overview/memory/',
  );
}

export type NotificationStatus = 'read' | 'unread';

export interface SystemNotification {
  actor: null | number;
  actor_name: string;
  content: string;
  created_at: string;
  event_type: string;
  extra_data: Record<string, unknown>;
  id: number;
  link: string;
  recipient_id: null | number;
  recipient_name: string;
  status: NotificationStatus;
  title: string;
}

export function getSystemNotificationsApi(
  limit = 20,
  status?: NotificationStatus,
) {
  return requestClient.get<{ items: SystemNotification[] }>(
    '/system-setting/notifications/',
    { params: status ? { limit, status } : { limit } },
  );
}

export function markNotificationReadApi(id: number) {
  return requestClient.post<{ item: SystemNotification }>(
    `/system-setting/notifications/${id}/read/`,
  );
}

export function markAllNotificationsReadApi() {
  return requestClient.post<{ updated: number }>(
    '/system-setting/notifications/read-all/',
  );
}
