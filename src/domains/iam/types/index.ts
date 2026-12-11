import type { StatusValue } from '@/shared/constants/status';

/** IAM 领域类型 */

export type AuthUser = {
  id: number;
  email: string;
  username: string;
  nickname: string;
  deptId?: number | null;
};

export type MenuNode = {
  id: number;
  parentId: number;
  name: string;
  path?: string | null;
  component?: string | null;
  componentName?: string | null;
  icon?: string | null;
  visible?: boolean;
  keepAlive?: boolean;
  alwaysShow?: boolean;
  children?: MenuNode[];
};

export type PermissionInfo = {
  user: AuthUser;
  roles: string[];
  permissions: string[];
  menus: MenuNode[];
  isSuperAdmin: boolean;
  mustChangePassword?: boolean;
};

export type LoginPayload = {
  email: string;
  password: string;
};

export type TokenPayload = {
  permissionInfo?: PermissionInfo;
  accessToken: string;
  sessionId: string;
  expiresTime: string;
  mustChangePassword?: boolean;
};

export type SysUser = {
  id: number;
  username: string;
  email: string;
  nickname: string;
  mobile?: string | null;
  deptId?: number | null;
  deptName?: string | null;
  status: StatusValue;
  remark?: string | null;
  loginIp?: string | null;
  loginDate?: string | null;
  createdAt?: string | null;
  roleIds?: number[];
  roleNames?: string[];
  canEditProfile?: boolean;
  managementProtected?: boolean;
  passwordResetProtected?: boolean;
};

export type SysRole = {
  id: number;
  name: string;
  code: string;
  sort: number;
  status: number;
  type: number;
  dataScope: number;
  remark?: string | null;
  createdAt?: string | null;
  menuIds?: number[];
  dataScopeDeptIds?: number[];
};

export type OperateLogModuleCode = 'user' | 'payment';

export type SysOperateLog = {
  id: number;
  userEmail: string;
  userNickname: string | null;
  userIp: string | null;
  moduleCode?: OperateLogModuleCode;
  module: string;
  actionName: string;
  target: string;
  resultCode: number;
  createdAt: string;
  projectName?: string | null;
  changes?: string | null;
};

export const DATA_SCOPE = {
  ALL: 1,
  CUSTOM: 2,
  DEPT: 3,
  DEPT_AND_CHILD: 4,
  SELF: 5,
} as const;

export const DATA_SCOPE_VALUE_ENUM = {
  [DATA_SCOPE.ALL]: { text: '全部数据' },
  [DATA_SCOPE.CUSTOM]: { text: '指定部门' },
  [DATA_SCOPE.DEPT]: { text: '本部门' },
  [DATA_SCOPE.DEPT_AND_CHILD]: { text: '本部门及以下' },
  [DATA_SCOPE.SELF]: { text: '仅本人' },
};

/** 角色 type：1 内置 / 2 自定义 */
export const ROLE_TYPE = {
  BUILTIN: 1,
  CUSTOM: 2,
} as const;

export const ROLE_TYPE_VALUE_ENUM = {
  [ROLE_TYPE.BUILTIN]: { text: '内置' },
  [ROLE_TYPE.CUSTOM]: { text: '自定义' },
};
