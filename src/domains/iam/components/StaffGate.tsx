import type { ReactNode } from 'react';
import { Navigate, Outlet, useLocation, useModel } from '@umijs/max';
import { Button, Result, Spin } from 'antd';
import { useAuth } from '../hooks/useAuth';
import { pagePaths } from '../utils/staffMenus';
import { getSession } from '@/shared/utils/storage';
import { t } from '@/shared/messages';

export default function StaffGate({
  children,
  notFound,
  denied,
}: {
  children?: ReactNode;
  notFound?: boolean;
  denied?: boolean;
}) {
  const { initialState, loading, refresh } = useModel('@@initialState');
  const { pathname } = useLocation();
  const auth = useAuth();
  const content = children ?? <Outlet />;
  if (loading || !initialState) return <Spin />;
  if (initialState.status === 'failed')
    return (
      <Result
        status="warning"
        title={t('auth.loadFailed')}
        extra={[
          <Button key="retry" onClick={refresh}>
            {t('auth.retry')}
          </Button>,
          <Button key="logout" loading={auth.loading} onClick={auth.logout}>
            {t('layout.logout')}
          </Button>,
        ]}
      />
    );
  if (initialState.status === 'guest' || !getSession())
    return pathname === '/login' ? <>{content}</> : <Navigate replace to="/login" />;
  if (initialState.status === 'restricted') {
    return pathname === '/change-password' ? (
      <>{content}</>
    ) : (
      <Navigate replace to="/change-password" />
    );
  }
  if (pathname === '/login' || pathname === '/change-password') return <Navigate replace to="/" />;
  const paths = pagePaths(initialState.permissionInfo?.menus ?? []);
  if (pathname === '/' && paths.length) return <Navigate replace to={paths[0]} />;
  if (!denied && (notFound || pathname === '/' || paths.includes(pathname))) return <>{content}</>;
  return (
    <Result
      status="403"
      title="403"
      subTitle={t('auth.unavailable')}
      extra={<Button href="/">{t('layout.backHome')}</Button>}
    />
  );
}
