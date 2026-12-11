import type { PageQuery, PageResult } from '@/shared/api/types';
import { apiRequest } from '@/shared/api/client';
import type { OperateLogModuleCode, SysOperateLog } from '../types';

const BASE = '/admin-api/system/operate-log';

export type OperateLogPageQuery = PageQuery & {
  userEmail?: string;
  module?: OperateLogModuleCode | 'system';
  actionName?: string;
  resultCode?: number;
  success?: boolean;
  beginTime?: string;
  endTime?: string;
};

export const operateLogService = {
  page(params: OperateLogPageQuery, signal?: AbortSignal) {
    return apiRequest<PageResult<SysOperateLog>>(`${BASE}/page`, {
      method: 'GET', signal, params: { ...params, includePayment: !params.module }, skipErrorToast: true,
    });
  },
  get({ id, moduleCode }: Pick<SysOperateLog, 'id' | 'moduleCode'>, signal?: AbortSignal) {
    const params = moduleCode === 'payment' ? { id, module: moduleCode } : { id };
    return apiRequest<SysOperateLog>(`${BASE}/get`, { method: 'GET', signal, params, skipErrorToast: true });
  },
};
