import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import Dashboard from '@/pages/Finance/Dashboard';
import { currencies } from '@/domains/finance/requests';
import { chartColors } from '@/domains/finance/charts/chartOptions';
import type { CurrencySummary } from '@/domains/finance/queries';

const query = vi.hoisted(() => vi.fn());
vi.mock('@umijs/max', () => ({ useAccess: () => ({ canExportPayments: true }), history: {} }));
vi.mock('@/pages/Finance/FinanceQuery', () => ({ useFinanceQuery: query, ProjectFilters: () => null }));
vi.mock('@/domains/finance/charts/DashboardChart', () => ({
  DashboardChart: ({ option }: { option: { series: { type: string }[] } }) =>
    createElement('div', { 'data-chart': option.series[0].type }),
}));

const aud = {
  currency: 'AUD', count: 4, total: '100.00',
  months: [{ name: '2026-03', amount: '100.00' }],
  methods: [{ name: 'Bank', count: 3, amount: '10.00' }, { name: 'Wise', count: 1, amount: '90.00' }],
};

function render(currency: string, groups: CurrencySummary[], projectId: number | 'all' = 'all',
  codes = groups.map(group => group.currency)) {
  query.mockReturnValue({ filterData: { currencies: codes }, data: {
    projectId, currency, byCurrency: groups, count: groups.reduce((n, group) => n + group.count, 0),
    projects: [{ id: 1, name: '测试项目' }],
  } });
  return renderToStaticMarkup(createElement(Dashboard));
}

describe('财务看板的筛选结果', () => {
  it('收款总额按筛选顺序展示，和服务端分组返回顺序无关', () => {
    function permutations(codes: string[]): string[][] {
      if (codes.length < 2) return [codes];
      return codes.flatMap(code => permutations(codes.filter(c => c !== code)).map(tail => [code, ...tail]));
    }
    const groups = ['CAD', 'CNY', 'EUR', 'JPY', 'USD'].map(currency => ({ ...aud, currency }));
    for (const codes of permutations(groups.map(g => g.currency))) {
      const html = render('all', groups, 'all', codes);
      const totals = html.split('aria-label="付款汇总"')[1].split('</section>')[0];
      expect(Array.from(totals.matchAll(/([A-Z]{3})<\/dt>/g), m => m[1]))
        .toEqual(['CNY', 'USD', 'EUR', ...codes.filter(c => c === 'CAD' || c === 'JPY')]);
    }
  });

  it('每种支持的付款币种都有独立的旗帜和柱形图颜色', () => {
    const html = render('all', currencies.map(currency => ({ ...aud, currency })));
    const summary = html.split('aria-label="付款汇总"')[1].split('</section>')[0];
    const sources = Array.from(summary.matchAll(/<img [^>]*src="([^"]+)"/g), match => match[1]);
    expect(new Set(sources).size).toBe(currencies.length);
    expect(new Set(chartColors.slice(0, currencies.length)).size).toBe(currencies.length);
  });

  it.each(['all', 1] as const)('项目 %s 的汇总列出所有原币金额，保留笔数和导出，去掉付款单跳转', projectId => {
    const groups = ['AUD','CAD','CNY','EUR','GBP','HKD','JPY','SGD','USD'].map((currency, i) => ({
      ...aud, currency, total: i === 6 ? '90071992547409.93' : String(1000 + i) + '.01',
    }));
    const html = render('all', groups, projectId, ['JPY','CAD','EUR','GBP','HKD','SGD','AUD','CNY','USD']);
    const summary = html.split('aria-label="付款汇总"')[1].split('</section>')[0];
    expect(summary).toContain('已付款笔数');
    expect(summary).toContain('36 笔');
    expect(summary).toContain('收款总额');
    expect(Array.from(summary.matchAll(/([A-Z]{3})<\/dt>/g), match => match[1]))
      .toEqual(['CNY','USD','EUR','JPY','CAD','GBP','HKD','SGD','AUD']);
    expect(summary.match(/<img /g)).toHaveLength(9);
    expect(summary).toMatch(/jp\.svg"[^>]*>JPY<\/dt><dd>90,071,992,547,409.93<\/dd>/);
    expect(summary).toMatch(/us\.svg"[^>]*>USD<\/dt><dd>1,008.01<\/dd>/);
    expect(html).not.toMatch(/查看(项目)?付款单/);
    expect(html).toContain('导出付款明细表');
  });

  it('所有币种直接展示两张图，即使只有一个币种仍按付款笔数显示占比', () => {
    for (const groups of [[aud], [aud, { ...aud, currency: 'CAD' }]]) {
      const html = render('all', groups);
      expect(html).toContain('data-chart="bar"');
      expect(html).toContain('data-chart="pie"');
      expect(html).toContain('按原币金额堆叠，未折算汇率');
      expect(html).toContain('按付款笔数计算占比');
      expect(html).toContain('75%');
      expect(html).not.toMatch(/各币种已付支出|选择单一币种|该方式金额占比/);
    }
  });

  it('单币种显示准确金额和月度表，环图按金额分布', () => {
    const html = render('AUD', [aud]);
    expect(html).toContain('/currency-flags/au.svg');
    expect(html).toContain('AUD 100.00');
    expect(html).toContain('4 笔');
    expect(html).not.toMatch(/查看(项目)?付款单/);
    expect(html).toContain('aria-label="月度已付支出"');
    expect(html).toContain('按已付金额计算占比');
    expect(html).toContain('90%');
    expect(html).not.toContain('笔数占比');
  });

  it.each(['all', 'CNY'])('%s 的月度图每页显示十个月，汇总仍覆盖全部月份', currency => {
    const months = Array.from({ length: 12 }, (_, i) => ({
      name: '2026-' + String(i + 1).padStart(2, '0'), amount: '10.00',
    }));
    const html = render(currency, [{ ...aud, currency: 'CNY', total: '120.00', months }]);
    expect(html).toContain('2026-01 至 2026-12 · 共 12 个月');
    expect(html).toContain('2026-03 至 2026-12');
    expect(html).toContain('共 12 个月，每页 10 个月');
    expect(html).toContain('aria-label="跳转月份范围"');
    expect(html).toContain('2 / 2');
    expect(html).toContain('CNY 120.00');
    if (currency === 'CNY') {
      expect(html).toContain('小计 CNY 100.00');
      const table = html.split('aria-label="月度已付支出"')[1].split('</table>')[0];
      expect(table.match(/scope="row"/g)).toHaveLength(10);
      expect(table).not.toContain('2026-02');
      expect(table).toContain('2026-12');
    }
  });

  it('单月没有多余的翻页控件，十年数据默认定位最近十个月', () => {
    const oneMonth = render('all', [aud]);
    expect(oneMonth).not.toContain('跳转月份范围');
    expect(oneMonth).toContain('2026-03 · 共 1 个月');
    expect(oneMonth).not.toContain('2026-03 至 2026-03');
    const html = render('all', [{ ...aud, months: [
      { name: '2017-01', amount: '0.01' }, { name: '2026-12', amount: '99.99' },
    ] }]);
    expect(html).toContain('共 120 个月，每页 10 个月');
    expect(html).toContain('12 / 12');
    expect(html).toContain('2026-03 至 2026-12');
    expect(html).toContain('AUD 100.00');
    expect(html).not.toContain('本期无已付款记录');
  });

  it('没有已付数据时提供重置入口，不绘制空图', () => {
    const html = render('all', []);
    expect(html).toContain('暂无已付款记录');
    expect(html).toContain('0 笔');
    expect(html).not.toContain('分币种收款总额');
    expect(html).not.toContain('/currency-flags/');
    expect(html).toContain('重置筛选');
    expect(html).not.toContain('data-chart=');
  });
});
