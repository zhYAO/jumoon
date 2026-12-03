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

export const userService = {
  page(params: UserPageQuery, silent = false) {
    return apiRequest<PageResult<SysUser>>(`${BASE}/page`, { method: 'GET', params, skipErrorToast: silent });
  },
  create(data: Record<string, any>) {
    return apiRequest<number>(`${BASE}/create`, { method: 'POST', data });
  },
  updatePassword(id: number, password: string) {
    return apiRequest<boolean>(`${BASE}/update-password`, {
      method: 'PUT',
      data: { id, password },
    });
  },
};
