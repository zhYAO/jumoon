import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { beforeEach, expect, it, vi } from 'vitest';
import StaffGate from '@/domains/iam/components/StaffGate';
import EntryPage from '@/pages/Entry';
import { TOKEN_KEY, REFRESH_TOKEN_KEY } from '@/shared/constants/storage';
import { getAccessToken, setSession } from '@/shared/utils/storage';

const state = vi.hoisted(() => ({
  loading: false,
  pathname: '/',
  initialState: { status: 'ready', permissionInfo: { menus: [] as { path: string }[] } },
}));
vi.mock('@umijs/max', () => ({
  useModel: () => state,
  useLocation: () => state,
  Navigate: ({ to }: { to: string }) => 'redirect=' + to,
}));
vi.mock('@/domains/iam/hooks/useAuth', () => ({ useAuth: () => ({ logout: vi.fn() }) }));

function render(pathname: string, denied = false) {
  state.pathname = pathname;
  return renderToStaticMarkup(createElement(StaffGate, { denied }, '页面内容'));
}

beforeEach(() => {
  state.loading = false;
  state.initialState = { status: 'ready', permissionInfo: { menus: [] } };
  setSession({ accessToken: 'current', sessionId: 'example', expiresTime: '' });
});

it('按服务端顺序进入首项，直接访问和刷新仍检查授权', () => {
  state.initialState.permissionInfo.menus = [{ path: '/analytics' }, { path: '/campaigns' }];
  expect(render('/')).toBe('redirect=/analytics');
  expect(render('/campaigns')).toBe('页面内容');
  expect(render('/system/user')).toContain('403');
  expect(render('/analytics', true)).toContain('403');
  state.loading = true;
  expect(render('/analytics')).not.toContain('页面内容');
  state.initialState.permissionInfo.menus = [];
  state.loading = false;
  expect(render('/analytics')).toContain('403');
});

it('无授权入口时保留空态和退出操作', () => {
  state.pathname = '/';
  const html = renderToStaticMarkup(createElement(StaffGate, {}, createElement(EntryPage)));
  expect(html).toContain('暂无可访问功能');
  expect(html).toContain('退出登录');
});

it('首次改密、会话读取失败和未登录时不渲染受限页面', () => {
  state.initialState.status = 'restricted';
  expect(render('/analytics')).toBe('redirect=/change-password');
  expect(render('/change-password')).toBe('页面内容');
  state.initialState.status = 'failed';
  const html = render('/analytics');
  expect(html).toMatch(/重\s*试/);
  expect(html).toContain('退出登录');
  expect(html).not.toContain('页面内容');
  setSession(null);
  state.initialState.status = 'guest';
  expect(render('/analytics')).toBe('redirect=/login');
  expect(render('/login')).toBe('页面内容');
});

it('恢复时清除旧持久凭证，新访问令牌仅留在内存中', () => {
  localStorage.setItem(TOKEN_KEY, 'legacy');
  localStorage.setItem(REFRESH_TOKEN_KEY, 'legacy-refresh');
  setSession({ accessToken: 'new-token', sessionId: 'example', expiresTime: '' });
  expect(getAccessToken()).toBe('new-token');
  expect(localStorage.length).toBe(0);
});
