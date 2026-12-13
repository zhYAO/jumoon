import staffRoutes from './staffRoutes.json';

type Route = {
  path: string;
  name?: string;
  layout?: false;
  hideInMenu?: boolean;
  wrappers?: string[];
  icon?: string;
  access?: string;
} & ({ component: string; redirect?: never } | { redirect: string; component?: never });

const routes: Route[] = [
  {
    path: '/login',
    layout: false,
    component: './Login',
    wrappers: ['@/domains/iam/components/StaffGate'],
  },
  {
    path: '/change-password',
    layout: false,
    component: './ChangePassword',
    wrappers: ['@/domains/iam/components/StaffGate'],
  },
  {
    path: '/',
    component: './Entry',
    hideInMenu: true,
  },

  ...staffRoutes,
  // 先重定向，再由目标页面的 StaffGate 校验员工授权。
  { path: '/home', layout: false, redirect: '/' },
  { path: '/finance', layout: false, redirect: '/finance/payments' },
  { path: '/finance/payment-requests', layout: false, redirect: '/finance/payments' },
  { path: '/finance/approvals', layout: false, redirect: '/finance/payments' },
  { path: '/user', layout: false, redirect: '/system/user' },
  { path: '/project', layout: false, redirect: '/campaigns' },
  { path: '/project/campaigns', layout: false, redirect: '/campaigns' },
  { path: '/project/execution', layout: false, redirect: '/campaigns' },
  { path: '/analytics/campaign', layout: false, redirect: '/analytics' },
  { path: '/analytics/finance', layout: false, redirect: '/analytics' },
  { path: '/analytics/management', layout: false, redirect: '/analytics' },
  { path: '/analytics/creators', layout: false, redirect: '/analytics' },
  { path: '*', layout: false, component: './404' },
];

export default routes;
