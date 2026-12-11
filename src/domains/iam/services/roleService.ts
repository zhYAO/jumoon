import { apiRequest } from '@/shared/api/client';
import type { PageQuery, PageResult } from '@/shared/api/types';
import type { SysRole } from '../types';

const BASE = '/admin-api/system/role';

export type RolePageQuery = PageQuery & { name?: string; code?: string; status?: number; type?: number };
export type RoleDetail = SysRole & { grants: { name: string; permission: string }[]; departments: string[]; paymentScope: number | null };

export const roleService = {
  page(params: RolePageQuery, signal?: AbortSignal) {
    return apiRequest<PageResult<SysRole>>(`${BASE}/page`, { method: 'GET', signal, params, skipErrorToast: true });
  },
  get(id: number, signal?: AbortSignal) {
    return apiRequest<RoleDetail>(`${BASE}/get`, { method: 'GET', signal, skipErrorToast: true, params: { id } });
  },
  listAllSimple(silent = false, assignable = false, purpose: 'create' | 'edit' = 'create', signal?: AbortSignal) {
    return apiRequest<{ id: number; name: string; code: string }[]>(`${BASE}/list-all-simple`, {
      method: 'GET', signal,
      params: assignable ? { assignable: true, purpose } : undefined,
      skipErrorToast: silent,
    });
  },
};
