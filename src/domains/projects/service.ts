import { apiRequest } from '@/shared/api/client';
import type { PageQuery, PageResult } from '@/shared/api/types';

export type Project = { id: number; name: string; code: string };
const base = '/admin-api/project';

export const projectService = {
  page(params: PageQuery & { name?: string }, signal?: AbortSignal) {
    return apiRequest<PageResult<Project>>(`${base}/page`, { method: 'GET', signal, params, skipErrorToast: true });
  },
  create(name: string, requestId: string) {
    return apiRequest<number>(`${base}/create`, { method: 'POST', data: { name, requestId }, skipErrorToast: true });
  },
};
