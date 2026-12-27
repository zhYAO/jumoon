import type { PageQuery, PageResult } from '@/shared/api/types';
import { apiRequest } from '@/shared/api/client';
import type { OperateLogModuleCode, SysOperateLog } from '../types';

const BASE = '/admin-api/system/operate-log';

export type OperateLogPageQuery = PageQuery & {
  userEmail?: string;
  actor?: string;
  module?: OperateLogModuleCode | 'system';
  actionName?: string;
  resultCode?: number;
  success?: boolean;
  beginTime?: string;
  endTime?: string;
};

export const operateLogService = {
  page(params: OperateLogPageQuery) {
    return apiRequest<PageResult<SysOperateLog>>(`${BASE}/page`, {
      method: 'GET', params: { ...params, includePayment: !params.module, includeProject: !params.module }, skipErrorToast: true,
    });
  },
  get({ id, moduleCode }: Pick<SysOperateLog, 'id' | 'moduleCode'>) {
    const params = moduleCode && moduleCode !== 'user' ? { id, module: moduleCode } : { id };
    return apiRequest<SysOperateLog>(`${BASE}/get`, { method: 'GET', params, skipErrorToast: true });
  },
};
