import { Children, createElement, isValidElement, type ReactNode } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import RequestList from '@/pages/Finance/RequestList';
import PaymentResults from '@/pages/Finance/PaymentResults';
import { requests, type Filters } from '@/domains/finance/requests';
import * as queryHook from '@/shared/hooks/useReadQuery';
import { Select } from 'antd';
import PaymentsWorkspace from '@/pages/Finance/PaymentsWorkspace';

const route = vi.hoisted(() => ({
  search: '',
  access: { canRequestPayment: true, canReviewPayment: true, canExportPayments: true },
}));

vi.mock('@umijs/max', () => ({
  history: { replace: vi.fn() },
  useAccess: () => route.access,
  useLocation: () => ({ pathname: '/finance/payments', search: route.search }),
  useModel: () => ({}),
}));

function renderPayments(search = '', canRequestPayment = true, canReviewPayment = true) {
  route.search = search;
  route.access.canRequestPayment = canRequestPayment;
  route.access.canReviewPayment = canReviewPayment;
  return renderToStaticMarkup(createElement(PaymentsWorkspace));
}

describe('付款管理页签', () => {
  it('将全部记录排在我的申请之后', () => {
    const html = renderPayments();
    const tabs = [...html.matchAll(/role="tab"[^>]*>([^<]+)<\/div>/g)].map(match => match[1]);
    expect(tabs).toEqual(['我的申请', '全部记录', '待处理', '已付款']);
  });

  it('财务仍默认进入待处理', () => {
    const html = renderPayments('', false);
    expect(html).toMatch(/aria-selected="true"[^>]*>待处理<\/div>/);
    expect(html).not.toContain('我的申请');
  });

  it.each([
    ['mine', '付款申请列表'],
    ['all', '付款申请列表'],
    ['queue', '付款申请列表'],
    ['paid', '已付款列表'],
  ])('加载 %s 时保留筛选栏和表头', (view, label) => {
    const html = renderPayments(`?view=${view}`);
    expect(html).toContain('aria-label="查询条件"');
    expect(html).toContain(`aria-label="${label}" aria-busy="true"`);
    expect(html).toMatch(/<thead[^>]*>.*付款金额.*<\/thead>/);
    expect(html).not.toMatch(/暂无(已付款记录|符合条件的付款申请)/);
  });
});

// Inspect the same Select and pagination elements that the page renders in the browser.
function childOfType(node: ReactNode, type: unknown): React.ReactElement | undefined {
  for (const child of Children.toArray(node)) {
    if (!isValidElement<{ children?: ReactNode }>(child)) continue;
    if (child.type === type) return child;
    const nested = childOfType(child.props.children, type);
    if (nested) return nested;
  }
}

it.each([null, undefined])('翻页复用项目选项，兼容 projects=%s', missing => {
  const projects = [{ id: 7, name: '夏季' }];
  const page = vi.spyOn(requests, 'page').mockResolvedValue({ list: [], total: 21 });
  // SSR has no effects. Supply the two completed reads while exercising the real page loader.
  const controller = new AbortController();
  function read(load: (filters: Filters, signal: AbortSignal) => Promise<unknown>, filters: Filters) {
    void load(filters, controller.signal);
    return { result: { loading: false, data: { filters, page: {
      list: [], total: 21, projects: filters.pageNo === 1 ? projects : missing,
    } } }, retry: vi.fn() };
  }
  vi.spyOn(queryHook, 'useReadQuery').mockImplementation(read as typeof queryHook.useReadQuery);
  function Pages() {
    const tree = RequestList({ view: 'all' });
    const pagination = childOfType(tree, PaymentResults)!;
    expect(childOfType(tree, Select)!.props.options).toEqual([{ value: 7, label: '夏季' }]);
    if (pagination.props.current === 1) pagination.props.onPageChange(2);
    return null;
  }
  renderToStaticMarkup(createElement(Pages));
  expect(page).toHaveBeenCalledWith({ view: 'all', pageNo: 1 }, controller.signal);
  expect(page).toHaveBeenLastCalledWith({ view: 'all', pageNo: 2, includeProjects: false }, controller.signal);
});
