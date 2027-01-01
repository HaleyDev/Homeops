import { requestClient } from '#/api/request';

export type CodeReviewRunStatus =
  | 'CANCELLED'
  | 'FAILED'
  | 'PENDING'
  | 'RUNNING'
  | 'SUCCEEDED';

export interface CodeReviewSkillSnapshot {
  name: string;
  version: string;
}

export interface CodeReviewRun {
  created_at: string;
  error_message: string;
  finished_at: null | string;
  id: number;
  skills?: CodeReviewSkillSnapshot[];
  started_at: null | string;
  status: CodeReviewRunStatus;
  updated_at: string;
}

export interface CodeReviewConfigEntry {
  created_at: string;
  current_version: null | string;
  description: string;
  id: number;
  skill_name: string;
}

export interface CodeReviewFinding {
  file_path?: null | string;
  line_end?: null | number;
  line_start?: null | number;
  message?: null | string;
  severity?: null | string;
  suggestion?: null | string;
}

export interface CodeReviewRunResult {
  findings: CodeReviewFinding[];
  finished_at: null | string;
  id: number;
  skills?: CodeReviewSkillSnapshot[];
  status: CodeReviewRunStatus;
  summary: string;
  suggestions: string;
}

export function getCodeReviewRunsApi() {
  return requestClient.get<CodeReviewRun[]>('/ai-review/runs/');
}

export function getCodeReviewRunResultApi(id: number) {
  return requestClient.get<CodeReviewRunResult>(
    `/ai-review/runs/${id}/result/`,
  );
}

export function getConfigEntriesApi() {
  return requestClient.get<CodeReviewConfigEntry[]>('/ai-review/configs/');
}

export function createConfigEntryApi(skillName: string) {
  return requestClient.post<CodeReviewConfigEntry>(
    '/ai-review/configs/',
    { skill_name: skillName },
  );
}

export function deleteConfigEntryApi(id: number) {
  return requestClient.delete(`/ai-review/configs/${id}/`);
}
