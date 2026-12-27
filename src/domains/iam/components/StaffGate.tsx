import type { ReactNode } from 'react';
import { PageLayout } from '@/shared/components/PageLayout';
import { Navigate, Outlet, useLocation, useModel } from '@umijs/max';
import { Button, Result, Spin } from 'antd';
import { useAuth } from '../hooks/useAuth';
import { pagePaths } from '../utils/staffMenus';
import { getSession } from '@/shared/utils/storage';
import { t } from '@/shared/messages';

function DevConnectionHint() {
  const { hostname, port, protocol } = window.location;
  if (hostname === '127.0.0.1') {
    return <>本地登录需要与服务配置的地址一致。默认开发地址为{' '}
      <a href={`${protocol}//localhost:${port}/`}>localhost:{port}</a>。</>;
  }
  return <>请检查本地后端和 PostgreSQL 是否运行，并查看 dev:all 终端中的提示。</>;
}

export default function StaffGate({
  children,
  notFound,
  denied,
}: {
  children?: ReactNode;
  notFound?: boolean;
  denied?: boolean;
}) {
  const { initialState, loading } = useModel('@@initialState');
  const { pathname } = useLocation();
  const auth = useAuth();
  const content = children ?? <Outlet />;
  if (loading || !initialState) return <PageLayout><Spin /></PageLayout>;
  if (initialState.status === 'failed')
    return (
      <PageLayout>
        <Result
          status="warning"
          title={t('auth.loadFailed')}
          subTitle={process.env.NODE_ENV === 'development' && <DevConnectionHint />}
          extra={[
            // Umi caches route access by pathname. Reload to match it with the recovered permissions.
            <Button key="retry" onClick={() => window.location.reload()}>
              {t('auth.retry')}
            </Button>,
            <Button key="logout" loading={auth.loading} onClick={auth.logout}>
              {t('layout.logout')}
            </Button>,
          ]}
        />
      </PageLayout>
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
    <PageLayout>
      <Result
        status="403"
        title="403"
        subTitle={t('auth.unavailable')}
        extra={<Button href="/">{t('layout.backHome')}</Button>}
      />
    </PageLayout>
  );
}
