import { apiRequest } from '@/shared/api/client';
import type { PageQuery, PageResult } from '@/shared/api/types';

export type Project = { canDelete: boolean; id: number; name: string; code: string };
const base = '/admin-api/project';

export const projectService = {
  page(params: PageQuery & { name?: string }) {
    return apiRequest<PageResult<Project>>(`${base}/page`, { method: 'GET', params, skipErrorToast: true });
  },
  remove(id: number) {
    return apiRequest<boolean>(base + '/delete', { method: 'DELETE', params: { id }, skipErrorToast: true });
  },
  create(name: string, requestId: string) {
    return apiRequest<number>(`${base}/create`, { method: 'POST', data: { name, requestId }, skipErrorToast: true });
  },
};
