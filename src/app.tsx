import { SidebarIcon } from '@/shared/icons/SidebarIcon';
import { isApiError } from '@/shared/api/client';
import { StaffAccountMenu } from '@/domains/iam/components/StaffAccountMenu';
import { observeSessionChange } from '@/domains/iam/hooks/useAuth';
import StaffGate from '@/domains/iam/components/StaffGate';
import { staffMenus, layoutMenus } from '@/domains/iam/utils/staffMenus';
import type { RequestConfig, RunTimeLayoutConfig } from '@umijs/max';
import { NavLink, history } from '@umijs/max';
import type { ReactNode } from 'react';
import { ConfigProvider, message } from 'antd';
import zhCN from 'antd/locale/zh_CN';
import dayjs from 'dayjs';
import 'dayjs/locale/zh-cn';
import logo from '@/assets/logo.png';
import { authService } from '@/domains/iam/services/authService';
import type { PermissionInfo } from '@/domains/iam/types';
import { t } from '@/shared/messages';
import { refreshAccessToken, redirectToLogin } from '@/shared/api/authSession';
import { clearTokens, getAccessToken, getSession } from '@/shared/utils/storage';
import { applyTheme, appTheme, colors } from '@/shared/theme';

applyTheme(document.documentElement);
document.documentElement.lang = 'zh-CN';
dayjs.locale('zh-cn');

export function rootContainer(children: ReactNode) {
  return <ConfigProvider button={{ autoInsertSpace: false }} locale={zhCN} theme={appTheme}>{children}</ConfigProvider>;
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
    const info = await authService.getPermissionInfo();
    if (sessionId !== getSession()?.sessionId) return { status: 'guest' };
    return {
      status: 'ready',
      currentUser: info.user,
      name: info.user.nickname || info.user.email,
      permissionInfo: { ...info, menus: staffMenus(info.menus) },
    };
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
    // 侧栏在布局内吸顶，由它自身撑开正文，避免固定模式额外渲染一个独立变宽的占位元素。
    fixSiderbar: false,
    className: 'jumoon-staff-layout',
    collapsedButtonRender: false,
    childrenRender: (dom) => <StaffGate>{dom}</StaffGate>,
    unAccessible: <StaffGate denied />,
    token: {
      sider: {
        colorMenuBackground: colors.pale,
        colorTextMenu: colors.text,
        colorTextMenuTitle: colors.text,
        colorTextMenuSelected: colors.primary,
        colorBgMenuItemSelected: colors.selected,
        colorTextMenuActive: colors.primary,
        colorTextMenuSecondary: colors.muted,
      },
    },

    logo: <img src={logo} alt="" />,
    title: 'JUMOON',
    menuHeaderRender: (image, _title, props) => props?.isMobile ? null : (
      <div className="jumoon-brand">{image}<h1>{props?.title}</h1></div>
    ),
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
      if (item.path && (item.isMobile || history.location.pathname !== item.path)) {
        // 侧栏 Tooltip 在挂载时就需要锚点，NavLink 会同步转发原生链接的 ref。
        return (
          <NavLink end to={item.path.replace('/*', '')} target={item.target} onClick={item.isMobile ? item.onClick : undefined}>
            {defaultDom}
          </NavLink>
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
          <span className="jumoon-toggle-content" aria-hidden>
            <SidebarIcon name={props.collapsed ? 'expand' : 'collapse'} />
            <span className="jumoon-toggle-label">{t('layout.collapseMenu')}</span>
          </span>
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
      if (options?.skipErrorHandler) return;
      const msg = error?.response?.data?.msg || error?.message || t('common.networkError');
      if (error?.response?.status === 401) {
        redirectToLogin();
      }
      message.error(msg);
    },
  },
};
