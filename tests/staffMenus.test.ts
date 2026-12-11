import { expect, it } from 'vitest';
import routes from '../config/routes';
import { pagePaths, staffMenus } from '@/domains/iam/utils/staffMenus';

const granted = [
  {
    id: 1,
    parentId: 0,
    name: '系统',
    path: '/system',
    children: ['dept', 'user', 'menu'].map((path, i) => ({
      id: i + 2,
      parentId: 1,
      name: path,
      path,
    })),
  },
];

it('首个业务切片只开放获授权的用户管理页面', () => {
  expect(pagePaths(staffMenus(granted))).toEqual(['/system/user']);
  expect(staffMenus([])).toEqual([]);
});

it('真实财务菜单沿用服务端授权，保留绝对看板路径和相对付款路径', () => {
  const finance = {
    id: 10, parentId: 0, name: '财务管理', path: '/finance',
    children: [
      { id: 11, parentId: 10, name: '财务看板', path: '/analytics' },
      { id: 12, parentId: 10, name: '付款管理', path: 'payments' },
    ],
  };
  expect(pagePaths(staffMenus([finance, ...granted]))).toEqual(['/analytics', '/finance/payments', '/system/user']);
  expect(pagePaths(staffMenus([{ ...finance, children: [finance.children[1]] }]))).toEqual(['/finance/payments']);
});

it('只保留已开放且获授权的页面，并沿用服务端顺序及相对路径', () => {
  const menus = staffMenus(granted, new Set(['/system/user', '/system/dept', '/home']));
  expect(pagePaths(menus)).toEqual(['/system/dept', '/system/user']);
});

it('仅授权原型工作台或审批的员工没有业务入口', () => {
  expect(staffMenus([
    { id: 20, parentId: 0, name: '工作台', path: '/home' },
    { id: 21, parentId: 0, name: '审批', path: '/finance/approvals' },
  ])).toEqual([]);
});

it('历史路径直接重定向到受守卫保护的目标页面', () => {
  const redirects = routes.filter(route => route.redirect);
  expect(redirects.some(route => route.path === '/finance')).toBe(true);
  for (const alias of redirects) {
    expect(alias.layout, alias.path).toBe(false);
    const target = routes.find(route => route.path === alias.redirect);
    expect(target?.component, alias.path).toBeTruthy();
    expect(target?.layout, alias.path).not.toBe(false);
  }
});
