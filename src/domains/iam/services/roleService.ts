import { apiRequest } from '@/shared/api/client';
import type { PageQuery, PageResult } from '@/shared/api/types';
import type { SysRole } from '../types';

const BASE = '/admin-api/system/role';

export type RolePageQuery = PageQuery & { name?: string; code?: string; status?: number; type?: number };
export type RoleDetail = SysRole & { grants: { name: string; permission: string }[]; departments: string[]; paymentScope: number | null };

export const roleService = {
  page(params: RolePageQuery) {
    return apiRequest<PageResult<SysRole>>(`${BASE}/page`, { method: 'GET', params, skipErrorToast: true });
  },
  get(id: number) {
    return apiRequest<RoleDetail>(`${BASE}/get`, { method: 'GET', skipErrorToast: true, params: { id } });
  },
  listAllSimple(silent = false, assignable = false, purpose: 'create' | 'edit' = 'create') {
    return apiRequest<{ id: number; name: string; code: string }[]>(`${BASE}/list-all-simple`, {
      method: 'GET',
      params: assignable ? { assignable: true, purpose } : undefined,
      skipErrorToast: silent,
    });
  },
};
