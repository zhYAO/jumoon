import { history } from '@umijs/max';
import { t } from '@/shared/messages';
import { clearTokens, getSession, setLogoutReason, setSession } from '@/shared/utils/storage';

const BASE = '/admin-api/system/auth';
export const AUTH_FREE_URLS = [
  BASE + '/refresh-token',
  BASE + '/login',
  BASE + '/logout',
  BASE + '/change-password',
];
export const csrfHeaders = { 'X-Jumoon-CSRF': '1' };

// Web Locks 将共享 Cookie 的轮换与登录、退出串行化。
export async function withSessionLock<T>(work: () => Promise<T>): Promise<T> {
  return await (globalThis.navigator?.locks?.request('jumoon.auth', work) ?? work());
}

// The current in-memory token payload owns this one-shot snapshot. Replacing or
// clearing the session also discards any unconsumed permissions.
export function consumeInlinePermissionInfo(sessionId?: string) {
  const session = getSession();
  if (!session || session.sessionId !== sessionId) return undefined;
  const info = session.permissionInfo;
  delete session.permissionInfo;
  return info;
}

let refreshing: Promise<boolean> | null = null;
export function refreshAccessToken(): Promise<boolean> {
  if (refreshing) return refreshing;
  const previous = getSession();
  refreshing = withSessionLock(async () => {
    if (getSession() !== previous) return false;
    const res = await fetch(BASE + '/refresh-token', {
      method: 'POST',
      headers: csrfHeaders,
      credentials: 'same-origin',
    });
    if (res.status === 401) return false;
    const body = await res.json();
    if (body.code === 401) return false;
    if (!res.ok || body.code !== 0 || !body.data?.accessToken || !body.data.sessionId) {
      throw new Error(body.msg || t('common.networkError'));
    }
    if (getSession() !== previous) return false;
    if (previous && body.data.sessionId !== previous.sessionId) return false;
    setSession({ ...body.data });
    return true;
  }).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

export function redirectToLogin(reason?: string) {
  clearTokens();
  setLogoutReason(reason);
  if (window.location.pathname !== '/login') history.replace('/login');
}
