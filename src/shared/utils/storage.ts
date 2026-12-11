import { LOGOUT_REASON_KEY, REFRESH_TOKEN_KEY, TOKEN_KEY } from '@/shared/constants/storage';
import type { TokenPayload } from '@/domains/iam/types';

let session: TokenPayload | null = null;

export const getSession = () => session;
export const getAccessToken = () => session?.accessToken ?? null;

export function setSession(next: TokenPayload | null) {
  session = next;
  // 老版本曾将两种凭证持久化。迁移后只信任服务端 Cookie 和标签内存。
  localStorage.removeItem(TOKEN_KEY);
  localStorage.removeItem(REFRESH_TOKEN_KEY);
}

export function clearTokens() {
  setSession(null);
}

export function setLogoutReason(reason?: string) {
  if (reason) {
    localStorage.setItem(LOGOUT_REASON_KEY, reason);
  }
}

/** 读取一次即清除，避免下次进入登录页重复提示 */
export function takeLogoutReason(): string | null {
  const reason = localStorage.getItem(LOGOUT_REASON_KEY);
  localStorage.removeItem(LOGOUT_REASON_KEY);
  return reason;
}
