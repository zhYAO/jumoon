import { SidebarIcon } from '@/shared/icons/SidebarIcon';
import { isAbortError, isApiError } from '@/shared/api/client';
import { StaffAccountMenu } from '@/domains/iam/components/StaffAccountMenu';
import { observeSessionChange } from '@/domains/iam/hooks/useAuth';
import StaffGate from '@/domains/iam/components/StaffGate';
import { ErrorBoundary } from '@/shared/components/ErrorBoundary';
import { readyState, layoutMenus } from '@/domains/iam/utils/staffMenus';
import type { RequestConfig, RunTimeLayoutConfig } from '@umijs/max';
import { Link, history } from '@umijs/max';
import type { ReactNode } from 'react';
import { ConfigProvider, message } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import dayjs from 'dayjs';
import 'dayjs/locale/zh-cn';
import logo from '@/assets/logo.webp';
import { authService } from '@/domains/iam/services/authService';
import type { PermissionInfo } from '@/domains/iam/types';
import { t } from '@/shared/messages';
import { consumeInlinePermissionInfo, refreshAccessToken, redirectToLogin } from '@/shared/api/authSession';
import { clearTokens, getAccessToken, getSession } from '@/shared/utils/storage';
import { appTheme } from '@/shared/theme';

document.documentElement.lang = 'zh-CN';
dayjs.locale('zh-cn');

export function rootContainer(children: ReactNode) {
  return <ConfigProvider locale={zhCN} theme={appTheme}><ErrorBoundary>{children}</ErrorBoundary></ConfigProvider>;
}

window.addEventListener('storage', observeSessionChange);
window.addEventListener('pageshow', (event) => {
  if (event.persisted) window.location.reload();
});

export type InitialStateType = {
  status: 'guest' | 'ready' | 'restricted' | 'failed';
  name?: string;
  currentUser?: PermissionInfo['user'];
  permissionInfo?: PermissionInfo;
};

export async function getInitialState(): Promise<InitialStateType> {
  try {
    if (!getSession()) {
      clearTokens();
      if (!(await refreshAccessToken())) return { status: 'guest' };
    }
    if (getSession()?.mustChangePassword) return { status: 'restricted' };
    const sessionId = getSession()?.sessionId;
    const info = consumeInlinePermissionInfo(sessionId) ?? await authService.getPermissionInfo();
    if (sessionId !== getSession()?.sessionId) return { status: 'guest' };
    return readyState(info);
  } catch (error) {
    if (isApiError(error) && error.code === 401 && !getSession()) return { status: 'guest' };
    return { status: 'failed' };
  }
}

export const layout: RunTimeLayoutConfig = ({ initialState }) => {
  const loggedIn = Boolean(initialState?.currentUser);
  return {
    pure: !loggedIn,
    navTheme: 'light',
    siderWidth: 216,
    className: 'jumoon-staff-layout',
    collapsedButtonRender: false,
    childrenRender: (dom) => <StaffGate>{dom}</StaffGate>,
    unAccessible: <StaffGate denied />,
    token: {
      sider: {
        colorMenuBackground: '#1b2144',
        colorTextMenu: '#dbd7ea',
        colorTextMenuTitle: '#fff',
        colorTextMenuSelected: '#fff',
        colorBgMenuItemSelected: '#2d345b',
        colorTextMenuActive: '#fff',
        colorTextMenuSecondary: '#dbd7ea',
      },
    },

    logo: <img src={logo} alt="" width={36} height={36} decoding="async" />,
    title: 'JUMOON',
    menu: {
      locale: false,
      defaultOpenAll: true,
      autoClose: false,
    },
    menuDataRender: () => layoutMenus(initialState?.permissionInfo?.menus ?? []),
    menuItemRender: (item, defaultDom) => {
      if (item.isUrl || item.children) {
        return defaultDom;
      }
      if (item.path && history.location.pathname !== item.path) {
        return (
          <Link to={item.path.replace('/*', '')} target={item.target}>
            {defaultDom}
          </Link>
        );
      }
      return defaultDom;
    },
    rightContentRender: false,
    actionsRender: false,
    avatarProps: false,
    menuFooterRender: (props) => props && (
      <div className="jumoon-sider-tools">
        <button
          className="jumoon-menu-toggle"
          type="button"
          title={t(props.collapsed ? 'layout.expandMenu' : 'layout.collapseMenu')}
          aria-label={t(props.collapsed ? 'layout.expandMenu' : 'layout.collapseMenu')}
          aria-expanded={!props.collapsed}
          onClick={() => props.onCollapse?.(!props.collapsed)}
        >
          <SidebarIcon name={props.collapsed ? 'expand' : 'collapse'} />
          <span className="jumoon-toggle-label" aria-hidden>{t('layout.collapseMenu')}</span>
        </button>
        <StaffAccountMenu name={initialState?.name ?? ''} roles={initialState?.permissionInfo?.roles ?? []} />
      </div>
    ),
  };
};

export const request: RequestConfig = {
  timeout: 15000,
  requestInterceptors: [
    (url, options) => {
      const token = getAccessToken();
      const headers: Record<string, string> = {
        ...(options.headers as Record<string, string> | undefined),
      };
      if (token) {
        headers.Authorization = `Bearer ${token}`;
      }
      return { url, options: { ...options, headers } };
    },
  ],
  errorConfig: {
    errorHandler(error: any, options) {
      if (options?.skipErrorHandler || isAbortError(error)) return;
      const msg = error?.response?.data?.msg || error?.message || t('common.networkError');
      if (error?.response?.status === 401) {
        redirectToLogin();
      }
      message.error(msg);
    },
  },
};
