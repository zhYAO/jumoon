import { apiRequest } from '@/shared/api/client';
import type { PageQuery, PageResult } from '@/shared/api/types';
import type { SysUser } from '../types';

const BASE = '/admin-api/system/user';

export type UserPageQuery = PageQuery & {
  email?: string;
  nickname?: string;
  status?: number;
  deptId?: number;
  roleId?: number;
};

export type EmployeeChanges = Partial<Pick<SysUser, 'nickname' | 'remark' | 'status' | 'roleIds'>> & {
  originalRoleIds?: number[];
};

export const userService = {
  page(params: UserPageQuery, silent = false) {
    return apiRequest<PageResult<SysUser>>(`${BASE}/page`, { method: 'GET', params, skipErrorToast: silent });
  },
  create(data: Record<string, any>) {
    return apiRequest<number>(`${BASE}/create`, { method: 'POST', data });
  },
  update(id: number, changes: EmployeeChanges) {
    return apiRequest<boolean>(`${BASE}/update`, { method: 'PUT', data: { id, ...changes }, skipErrorToast: true });
  },
  remove(id: number) {
    return apiRequest<boolean>(`${BASE}/delete`, { method: 'DELETE', params: { id } });
  },
  updateStatus(id: number, status: SysUser['status']) {
    return apiRequest<boolean>(`${BASE}/update-status`, { method: 'PUT', data: { id, status }, skipErrorToast: true });
  },
  updatePassword(id: number, password: string) {
    return apiRequest<boolean>(`${BASE}/update-password`, {
      method: 'PUT',
      data: { id, password },
    });
  },
};
