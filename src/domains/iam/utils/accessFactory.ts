import type { PermissionInfo } from '../types';

/** 由权限信息生成 umi access map */
export function buildAccessMap(info?: PermissionInfo | null) {
  const perms = new Set(info?.permissions || []);
  const superAdmin = !!info?.isSuperAdmin;
  const has = (code: string) => superAdmin || perms.has(code);

  return {
    canRequestPayment: has('finance:request:create'),
    canReviewPayment: has('finance:request:review'),
    canDeletePaidPayment: superAdmin,
    canImportPayments: has('finance:request:import'),
    canExportPayments: has('finance:request:export'),
    canProjectCreate: has('project:create'),
    // 进入用户管理页与列表查询是同一能力（页面/查询按钮共用 system:user:query）
    canUserList: has('system:user:query'),
    canUserCreate: has('system:user:create'),
    canUserUpdate: has('system:user:update'),
    canUserDelete: has('system:user:delete'),
    canUserUpdatePassword: has('system:user:update-password'),
    canRoleQuery: has('system:role:query'),
    canOperateLogQuery: has('system:operate-log:query'),
  };
}

export type AccessMap = ReturnType<typeof buildAccessMap>;
