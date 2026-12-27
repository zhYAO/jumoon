import { apiRequest } from '@/shared/api/client';
import type { PageQuery, PageResult } from '@/shared/api/types';

export type ProjectMember = { membershipId: number; name: string; otherProjects: string[] };
export type CreatorMatch = { name: string; projects: string[] };
export type Project = {
  id: number;
  name: string;
  code: string;
  creators: ProjectMember[];
  paymentCount: number;
  canDelete: boolean;
};
const base = '/admin-api/project';

export const projectService = {
  page(params: PageQuery & { name?: string }) {
    return apiRequest<PageResult<Project>>(`${base}/page`, { method: 'GET', params, skipErrorToast: true });
  },
  remove(id: number) {
    return apiRequest<boolean>(base + '/delete', { method: 'DELETE', params: { id }, skipErrorToast: true });
  },
  create(name: string, requestId: string, creatorNames: string[]) {
    return apiRequest<number>(`${base}/create`, { method: 'POST', data: { name, requestId, creatorNames }, skipErrorToast: true });
  },
  findCreators(name: string) {
    return apiRequest<CreatorMatch[]>(`${base}/creators`, { method: 'GET', params: { name }, skipErrorToast: true });
  },
  addCreators(id: number, creatorNames: string[]) {
    return apiRequest<number>(`${base}/${id}/creators`, { method: 'POST', data: { creatorNames }, skipErrorToast: true });
  },
  removeCreator(id: number, membershipId: number) {
    return apiRequest<boolean>(`${base}/${id}/creators/${membershipId}`, { method: 'DELETE', skipErrorToast: true });
  },
};
