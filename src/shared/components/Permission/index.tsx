import { useAccess } from '@umijs/max';
import type { ReactNode } from 'react';
import type { AccessMap } from '@/domains/iam/utils/accessFactory';

type Props = {
  accessKey: keyof AccessMap;
  children: ReactNode;
};

/**
 * 按前端权限隐藏操作，服务端仍独立校验请求权限。
 */
export function Permission({ accessKey, children }: Props) {
  const access = useAccess();
  return access?.[accessKey] ? <>{children}</> : null;
}
