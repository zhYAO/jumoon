import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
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
  it.each([
    [false, false, 'paid'], [true, false, 'mine'], [false, true, 'queue'], [true, true, 'mine'],
  ] as const)('申请权限 %s、审批权限 %s 时，直达已授权页签或回到首个入口 %s', (create, review, first) => {
    for (const view of ['mine', 'queue', 'all', 'paid', 'invalid']) {
      const allowed = view === 'all' || view === 'paid' || (view === 'mine' && create) || (view === 'queue' && review);
      const selected = allowed ? view : first;
      const html = renderPayments('?view=' + view, create, review);
      expect(html).toContain(selected === 'paid' ? 'aria-label="已付款列表"' : 'aria-label="付款申请列表"');
      expect(html).not.toContain('ant-tabs-ink-bar-animated');
      expect(html.match(/aria-selected="true"/g)).toHaveLength(1);
    }
  });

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
    expect(html).not.toMatch(/<thead[^>]*>.*申请编号.*<\/thead>/);
    expect(html).toContain(view === 'paid' ? '付款完成时间' : '申请时间');
    expect(html).not.toMatch(/暂无(已付款记录|符合条件的付款申请)/);
  });
});

it('运营能切换到全部记录，默认仍为我的申请和所有项目', () => {
  const html = renderPayments('', true, false);
  expect(html).toMatch(/aria-selected="true"[^>]*>我的申请<\/div>/);
  expect(html).toContain('所有项目');
  expect(html).not.toContain('待处理');
  expect(renderPayments('?view=all', true, false)).toMatch(/aria-selected="true"[^>]*>全部记录<\/div>/);
});
