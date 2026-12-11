/**
 * 登录会话的关键行为：静默续期、并发合并、失败回登录页。
 * 这里连着真实的 authSession 一起测，只替换 umi 的 request/history 与全局 fetch。
 */
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { message } from 'antd';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const model = { setInitialState: vi.fn(), refresh: vi.fn() };
const request = vi.fn();
const historyReplace = vi.fn();

vi.mock('@umijs/max', () => ({
  useModel: () => model,
  request: (...args: any[]) => request(...args),
  history: { replace: (...args: any[]) => historyReplace(...args) },
}));

vi.mock('@/domains/iam/components/StaffGate', () => ({ default: () => null }));
vi.mock('@/domains/iam/components/StaffAccountMenu', () => ({ StaffAccountMenu: () => null }));

vi.mock('antd', () => ({
  message: { error: vi.fn(), success: vi.fn(), warning: vi.fn() },
}));

import { apiBlobRequest, apiRequest, isApiError, isAbortError } from '@/shared/api/client';
import { clearTokens, getAccessToken, setSession, takeLogoutReason } from '@/shared/utils/storage';

const URL = '/admin-api/system/user/page';
const LOGIN_URL = '/admin-api/system/auth/login';

const okBody = (data: any) => ({ code: 0, data, msg: '' });
const errBody = (code: number, msg: string) => ({ code, data: null, msg });

function mockRefreshResponse(body: any, ok = true) {
  const fetchMock = vi.fn().mockResolvedValue({ ok, json: async () => body });
  vi.stubGlobal('fetch', fetchMock);
  return fetchMock;
}

beforeEach(() => {
  request.mockReset();
  historyReplace.mockReset();
  setSession({ accessToken: 'old-access', sessionId: 'test-session', expiresTime: '' });
});

describe('apiRequest', () => {
  it('成功时解包 data', async () => {
    request.mockResolvedValue(okBody({ list: [], total: 0 }));
    await expect(apiRequest(URL)).resolves.toEqual({ list: [], total: 0 });
  });

  it('业务失败时抛出后端提示', async () => {
    request.mockResolvedValue(errBody(400, '邮箱已存在'));
    await expect(apiRequest(URL)).rejects.toThrow('邮箱已存在');
  });

  it('没有权限时提示业务错误，不跳登录', async () => {
    request.mockResolvedValue(errBody(403, '没有该操作权限'));
    await expect(apiRequest(URL)).rejects.toThrow('没有该操作权限');
    expect(historyReplace).not.toHaveBeenCalled();
  });

  it('响应结构不合法时抛出可读错误', async () => {
    request.mockResolvedValue(undefined);
    await expect(apiRequest(URL)).rejects.toThrow('接口响应异常');
  });

  it('业务码 401 时先续期再重试，调用方无感', async () => {
    request
      .mockResolvedValueOnce(errBody(401, '未登录或登录已过期'))
      .mockResolvedValueOnce(okBody({ list: [1], total: 1 }));
    mockRefreshResponse(okBody({ accessToken: 'new-access', sessionId: 'test-session' }));

    await expect(apiRequest(URL)).resolves.toEqual({ list: [1], total: 1 });
    expect(request).toHaveBeenCalledTimes(2);
    expect(getAccessToken()).toBe('new-access');
    expect(historyReplace).not.toHaveBeenCalled();
  });

  it('网络层 401 也会走续期重试', async () => {
    request
      .mockRejectedValueOnce({ response: { status: 401 } })
      .mockResolvedValueOnce(okBody('ok'));
    mockRefreshResponse(okBody({ accessToken: 'new-access', sessionId: 'test-session' }));

    await expect(apiRequest(URL)).resolves.toBe('ok');
    expect(request).toHaveBeenCalledTimes(2);
  });

  it('续期失败时清 token 并 回登录页', async () => {
    request.mockResolvedValue(errBody(401, '未登录或登录已过期'));
    mockRefreshResponse(errBody(401, '刷新令牌无效或已过期'));

    await expect(apiRequest(URL)).rejects.toThrow('未登录或登录已过期');
    expect(getAccessToken()).toBeNull();
    expect(historyReplace).toHaveBeenCalledWith(
      '/login',
    );
  });

  it('续期成功但重试仍未授权时也回登录页，不会静默失败', async () => {
    request.mockResolvedValue(errBody(401, '未登录或登录已过期'));
    mockRefreshResponse(okBody({ accessToken: 'new-access', sessionId: 'test-session' }));

    await expect(apiRequest(URL)).rejects.toThrow('未登录或登录已过期');
    expect(request).toHaveBeenCalledTimes(2);
    expect(historyReplace).toHaveBeenCalled();
  });

  it('没有员工会话时不发续期请求，直接回登录页', async () => {
    clearTokens();
    request.mockResolvedValue(errBody(401, '未登录或登录已过期'));
    const fetchMock = mockRefreshResponse(okBody({}));

    await expect(apiRequest(URL)).rejects.toThrow();
    expect(fetchMock).not.toHaveBeenCalled();
    expect(historyReplace).toHaveBeenCalled();
  });

  it('登录接口自身不做续期重试，避免递归', async () => {
    request.mockResolvedValue(errBody(401, '未登录或登录已过期'));
    const fetchMock = mockRefreshResponse(okBody({}));

    await expect(
      apiRequest(LOGIN_URL, { method: 'POST', data: {} }),
    ).rejects.toThrow();
    expect(fetchMock).not.toHaveBeenCalled();
    expect(request).toHaveBeenCalledTimes(1);
    expect(historyReplace).not.toHaveBeenCalled();
  });

  it('并发 401 只触发一次续期', async () => {
    request.mockImplementation(async (url: string, options: any) => {
      const calls = request.mock.calls.length;
      return calls <= 3 ? errBody(401, '过期') : okBody(`retry-${url}-${!!options}`);
    });
    const fetchMock = mockRefreshResponse(
      okBody({ accessToken: 'new-access', sessionId: 'test-session' }),
    );

    const results = await Promise.all([
      apiRequest('/a'),
      apiRequest('/b'),
      apiRequest('/c'),
    ]);

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(results).toHaveLength(3);
  });

  it('业务错误抛出 ApiError，便于页面吞掉而不是红屏', async () => {
    request.mockResolvedValue(errBody(400, '存在子部门，无法删除'));
    try {
      await apiRequest(URL);
      throw new Error('should have rejected');
    } catch (e) {
      expect(isApiError(e)).toBe(true);
      expect((e as Error).message).toBe('存在子部门，无法删除');
    }
  });

  it('非 401 的网络异常转为 ApiError，不误清 token', async () => {
    request.mockRejectedValue({ response: { status: 500 }, message: 'boom' });
    try {
      await apiRequest(URL);
      throw new Error('should have rejected');
    } catch (e) {
      expect(isApiError(e)).toBe(true);
      expect((e as Error).message).toBe('boom');
    }
    expect(getAccessToken()).toBe('old-access');
    expect(historyReplace).not.toHaveBeenCalled();
  });

  it('续期时网络中断会保留身份，可在连接恢复后重试', async () => {
    request.mockResolvedValue(errBody(401, '过期'));
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('网络中断')));
    await expect(apiRequest(URL)).rejects.toThrow('网络中断');
    expect(getAccessToken()).toBe('old-access');
    expect(historyReplace).not.toHaveBeenCalled();
  });

  it('迟到的鉴权失败不会用新员工身份重复旧请求', async () => {
    request.mockImplementationOnce(async () => {
      setSession({ accessToken: 'other-access', sessionId: 'other', expiresTime: '' });
      return errBody(401, '旧会话结束');
    });
    const refresh = mockRefreshResponse(okBody({}));
    await expect(apiRequest(URL)).rejects.toThrow('旧会话结束');
    expect(refresh).not.toHaveBeenCalled();
    expect(getAccessToken()).toBe('other-access');
    expect(historyReplace).not.toHaveBeenCalled();
  });

  it('账号被顶下线时把原因带到登录页', async () => {
    const kicked = '账号已在其它设备登录，当前会话已下线';
    request.mockResolvedValue(errBody(401, kicked));
    mockRefreshResponse(errBody(401, '刷新令牌无效或已过期'));

    await expect(apiRequest(URL)).rejects.toThrow(kicked);
    expect(takeLogoutReason()).toBe(kicked);
    // 只提示一次
    expect(takeLogoutReason()).toBeNull();
  });

  it('已经在登录页时不再重复跳转', async () => {
    (globalThis as any).window.location = { pathname: '/login', search: '' };
    request.mockResolvedValue(errBody(401, '过期'));
    mockRefreshResponse(errBody(401, '无效'));

    await expect(apiRequest(URL)).rejects.toThrow();
    expect(historyReplace).not.toHaveBeenCalled();
  });
});


describe('二进制下载', () => {
  it('先续期，再用新 token 下载，优先解码 UTF-8 文件名', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(Response.json(errBody(401, '需要续期'), { status: 401 }))
      .mockResolvedValueOnce(Response.json(okBody({ accessToken:'new', sessionId:'test-session' })))
      .mockResolvedValueOnce(new Response('PDF', { headers: {
        'Content-Disposition': "attachment; filename=\"test.pdf\"; filename*=UTF-8''%E5%90%88%E4%BD%9C.pdf",
      } }));
    vi.stubGlobal('fetch',fetchMock);
    const file = await apiBlobRequest('/file');
    expect(file.name).toBe('合作.pdf');
    expect(await file.blob.text()).toBe('PDF');
    expect(fetchMock.mock.calls[2][1].headers.Authorization).toBe('Bearer new');
  });

  it('续期期间切换员工，终止原下载', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(Response.json(errBody(401, '需要续期'), { status:401 }))
      .mockImplementationOnce(async () => {
        setSession({ accessToken:'other', sessionId:'other', expiresTime:'' });
        return Response.json(okBody({ accessToken:'renewed-old', sessionId:'test-session' }));
      });
    vi.stubGlobal('fetch',fetchMock);
    await expect(apiBlobRequest('/file')).rejects.toMatchObject({ code:401 });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(getAccessToken()).toBe('other');
    expect(historyReplace).not.toHaveBeenCalled();
  });

  it('编码异常时使用 ASCII 文件名', async () => {
    vi.stubGlobal('fetch',vi.fn().mockResolvedValue(new Response('', { headers:{
      'Content-Disposition': "attachment; filename=\"report.xlsx\"; filename*=UTF-8''%FF",
    } })));
    expect((await apiBlobRequest('/file')).name).toBe('report.xlsx');
  });

  it('付款与 Excel 使用浏览器生成边界的 FormData', async () => {
    const { requests } = await import('@/domains/finance/requests');
    const { paymentExcel } = await import('@/domains/finance/excel');
    request.mockResolvedValue(okBody(1));
    const receipt = new File(['%PDF-'], 'receipt.pdf');
    await requests.act(1,{ action:'pay', version:2, receipt },'key');
    const options = request.mock.calls[0][1];
    expect(options.headers).not.toHaveProperty('Content-Type');
    expect(options.data.get('receipt')).toBe(receipt);
    expect(JSON.parse(options.data.get('payload'))).toEqual({ action:'pay',version:2,requestId:'key' });
    await paymentExcel.confirm(receipt,[2,3],'hash','checksum');
    expect(request.mock.calls[1][1].data.getAll('rows')).toEqual(['[2,3]']);
  });
});


describe('内联权限与取消', () => {
  const info = { roles: [], permissions: [], isSuperAdmin: false, user: { nickname: '员工' }, menus: [] };
  const payload = { accessToken: 'new', expiresTime: '', sessionId: 'test-session', permissionInfo: info };

  it('权限只由匹配的会话消费一次，退出时清除', async () => {
    const { refreshAccessToken, consumeInlinePermissionInfo } = await import('@/shared/api/authSession');
    mockRefreshResponse(okBody(payload));
    await refreshAccessToken();
    expect(consumeInlinePermissionInfo('other')).toBeUndefined();
    expect(consumeInlinePermissionInfo(payload.sessionId)).toEqual(info);
    expect(consumeInlinePermissionInfo(payload.sessionId)).toBeUndefined();
    await refreshAccessToken();
    clearTokens();
    expect(consumeInlinePermissionInfo(payload.sessionId)).toBeUndefined();
  });

  it('刷新恢复只请求 refresh-token', async () => {
    vi.stubGlobal('document', { documentElement: {} });
    try {
      const { getInitialState } = await import('@/app');
      clearTokens();
      const fetch = mockRefreshResponse(okBody(payload));
      expect(await getInitialState()).toMatchObject({ status: 'ready', permissionInfo: info });
      expect(fetch).toHaveBeenCalledTimes(1);
      expect(fetch.mock.calls[0][0]).toBe('/admin-api/system/auth/refresh-token');
      expect(request).not.toHaveBeenCalled();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('登录直接写入菜单，仅请求 login', async () => {
    const { useAuth } = await import('@/domains/iam/hooks/useAuth');
    let login!: ReturnType<typeof useAuth>['login'];
    function Capture() { login = useAuth().login; return null; }
    renderToStaticMarkup(createElement(Capture));
    request.mockResolvedValue(okBody(payload));
    await login({ email: 'staff', password: 'password' });
    expect(model.setInitialState).toHaveBeenCalledWith(expect.objectContaining({ status: 'ready', permissionInfo: info }));
    expect(model.refresh).not.toHaveBeenCalled();
    expect(request).toHaveBeenCalledTimes(1);
    expect(request.mock.calls[0][0]).toBe(LOGIN_URL);
  });

  it.each(['axios', 'fetch', 'signal'])('取消 %s 不提示、不续期、不跳登录', async mode => {
    const controller = new AbortController();
    const fetch = mockRefreshResponse(okBody({}));
    vi.mocked(message.error).mockClear();
    if (mode === 'signal') {
      request.mockImplementation(async () => { controller.abort(); return errBody(401, '过期'); });
    } else if (mode === 'axios') {
      request.mockRejectedValue({ code: 'ERR_CANCELED', response: { status: 401 } });
    } else {
      fetch.mockRejectedValue(new DOMException('取消', 'AbortError'));
    }
    const send = mode === 'fetch' ? apiBlobRequest : apiRequest;
    await expect(send(URL, { signal: controller.signal })).rejects.toSatisfy(isAbortError);
    expect(fetch).toHaveBeenCalledTimes(mode === 'fetch' ? 1 : 0);
    expect(message.error).not.toHaveBeenCalled();
    expect(historyReplace).not.toHaveBeenCalled();
  });
});
