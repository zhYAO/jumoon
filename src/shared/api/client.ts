import { message } from 'antd';
import { request } from '@umijs/max';
import { t } from '@/shared/messages';
import { AUTH_FREE_URLS, csrfHeaders, redirectToLogin, refreshAccessToken } from './authSession';
import { getSession } from '@/shared/utils/storage';
import type { ApiResult } from './types';

const UNAUTHORIZED_CODE = 401;

export class ApiError extends Error {
  code: number;
  constructor(msg: string, code: number) {
    super(msg);
    this.name = 'ApiError';
    this.code = code;
  }
}

/** MFSU 可能打出多份模块，不能只靠 instanceof */
export function isApiError(e: unknown): e is ApiError {
  return Boolean(e && typeof e === 'object' && (e as { name?: string }).name === 'ApiError');
}

export function isAbortError(error: unknown): boolean {
  const value = error as { name?: string; code?: string } | null;
  return value?.name === 'AbortError' || value?.code === 'ERR_CANCELED';
}

function checkCancellation(signal?: AbortSignal, error?: unknown) {
  if (isAbortError(error)) throw error;
  if (signal?.aborted) throw new DOMException('请求已取消', 'AbortError');
}

type RequestOptions = Record<string, any> & {
  /** 背景请求失败时不弹提示（由调用方自己处理） */
  signal?: AbortSignal;
  skipErrorToast?: boolean;
};

type Attempt<T> = { res?: ApiResult<T | null>; unauthorized: boolean };

async function call<T>(url: string, options?: Record<string, any>) {
  const headers = { ...(['POST', 'PUT', 'PATCH', 'DELETE'].includes(options?.method?.toUpperCase()) ? csrfHeaders : {}), ...(options?.headers || {}) };
  return request<ApiResult<T>>(url, { ...options, headers, skipErrorHandler: true });
}

function fail<T>(res: ApiResult<T> | undefined, skipToast?: boolean): never {
  const code = typeof res?.code === 'number' ? res.code : -1;
  const msg = res?.msg || (res && typeof res.code === 'number' ? t('common.requestFailed') : t('common.responseInvalid'));
  const err = new ApiError(msg, code);
  if (!skipToast && code !== UNAUTHORIZED_CODE) {
    message.error(msg);
  }
  throw err;
}

function unwrap<T>(res: ApiResult<T | null> | undefined, skipToast?: boolean): T {
  if (!res || typeof res.code !== 'number' || res.code !== 0) {
    fail(res, skipToast);
  }
  return res.data as T;
}

async function attempt<T>(
  url: string,
  options?: Record<string, any>,
  skipToast?: boolean,
): Promise<Attempt<T>> {
  try {
    const res = await call<T>(url, options);
    return { res, unauthorized: res?.code === UNAUTHORIZED_CODE };
  } catch (e: any) {
    checkCancellation(options?.signal, e);
    if (e?.response?.status === UNAUTHORIZED_CODE) {
      return { unauthorized: true, res: e.response.data };
    }
    if (isApiError(e)) throw e;
    const msg = e?.response?.data?.msg || e?.message || t('common.networkError');
    return fail(
      { code: typeof e?.response?.status === 'number' ? e.response.status : -1, data: null, msg } as ApiResult<T>,
      skipToast,
    );
  }
}

/**
 * 调用后端并解包 { code, data, msg }。
 * 令牌过期时静默续期并重试一次；续期或重试仍失败才回登录页。
 */
export async function apiRequest<T>(url: string, options?: RequestOptions): Promise<T> {
  const { skipErrorToast, ...rest } = options || {};
  return withSessionRetry(url, () => attempt<T>(url, rest, skipErrorToast), skipErrorToast, rest.signal);
}

async function withSessionRetry<T>(url: string, send: () => Promise<Attempt<T>>, skipErrorToast?: boolean, signal?: AbortSignal): Promise<T> {
  const sessionId = getSession()?.sessionId;
  checkCancellation(signal);
  const first = await send();
  checkCancellation(signal);
  if (!first.unauthorized) {
    return unwrap<T>(first.res, skipErrorToast);
  }

  const reason = first.res?.msg || t('auth.sessionExpired');
  if (AUTH_FREE_URLS.includes(url) || sessionId !== getSession()?.sessionId) {
    throw new ApiError(reason, UNAUTHORIZED_CODE);
  }
  const refreshed = sessionId && await refreshAccessToken().catch(error => {
    checkCancellation(signal, error);
    throw error;
  });
  checkCancellation(signal);
  if (refreshed && sessionId === getSession()?.sessionId) {
    const retry = await send();
    checkCancellation(signal);
    if (!retry.unauthorized) {
      return unwrap<T>(retry.res, skipErrorToast);
    }
  }

  if (sessionId === getSession()?.sessionId) redirectToLogin(reason);
  throw new ApiError(reason, UNAUTHORIZED_CODE);
}

type Download = { blob: Blob; name: string };

function downloadName(header: string) {
  const encoded = /(?:^|;)\s*filename\*=UTF-8''([^;]+)/i.exec(header)?.[1];
  if (encoded) {
    try { return decodeURIComponent(encoded.trim()); } catch { /* Read the ASCII fallback. */ }
  }
  const plain = /(?:^|;)\s*filename=(?:"([^"]+)"|([^;]+))/i.exec(header);
  return plain?.[1] || plain?.[2]?.trim() || 'download';
}

export function apiBlobRequest(url: string, options: { signal?: AbortSignal; params?: Record<string, unknown>; skipErrorToast?: boolean } = {}) {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(options.params || {})) {
    if (value != null) query.set(key, String(value));
  }
  return withSessionRetry<Download>(url, async () => {
    const token = getSession()?.accessToken;
    let response: Response;
    try {
      response = await fetch(query.size ? url + '?' + query : url, {
        signal: options.signal, credentials: 'same-origin', headers: token ? { Authorization: 'Bearer ' + token } : {},
      });
    } catch (error) {
      checkCancellation(options.signal, error);
      return fail({ code: -1, data: null, msg: t('common.networkError') }, options.skipErrorToast);
    }
    if (!response.ok) {
      const error = await response.json().catch(cause => {
        checkCancellation(options.signal, cause);
        return null;
      });
      return { unauthorized: response.status === 401, res: {
        code: error?.code ?? response.status, msg: error?.msg || t('common.requestFailed'), data: null,
      } };
    }
    const data = { blob: await response.blob(), name: downloadName(response.headers.get('Content-Disposition') || '') };
    return { unauthorized: false, res: { code: 0, data, msg: '' } };
  }, options.skipErrorToast, options.signal);
}

function bindUnhandledRejectionGuard() {
  const w = typeof window === 'undefined' ? undefined : (window as any);
  if (!w?.addEventListener) return;
  const handler = (event: PromiseRejectionEvent) => {
    if (!isApiError(event.reason) && !isAbortError(event.reason)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  };
  if (w.__jumoonApiErrorHandler) {
    w.removeEventListener('unhandledrejection', w.__jumoonApiErrorHandler, true);
    w.removeEventListener('unhandledrejection', w.__jumoonApiErrorHandler);
  }
  w.__jumoonApiErrorHandler = handler;
  w.addEventListener('unhandledrejection', handler, true);
}

bindUnhandledRejectionGuard();
