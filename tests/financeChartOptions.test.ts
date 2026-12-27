import { describe, expect, it } from 'vitest';
import { amountBarChart, paymentCountPie, paymentMethodPie } from '@/domains/finance/charts/chartOptions';
import { methodDistribution } from '@/domains/finance/dashboard';

const jpy = {
  currency: 'JPY', total: '90071992547409.93', count: 1,
  months: [{ name: '2026-11', amount: '90071992547409.93' }],
  methods: [{ count: 1, name: 'Wise', amount: '90071992547409.93' }],
};
const usd = {
  currency: 'USD', total: '10.10', count: 1,
  months: [{ name: '2026-10', amount: '10.10' }],
  methods: [{ count: 1, name: 'Bank', amount: '10.10' }],
};

describe('finance overview chart amounts', () => {
  it('仅有一分钱的月份不再细分为小于一分的刻度', () => {
    const cent = { ...usd, total: '0.01', months: [{ name: '2024-06', amount: '0.01' }] };
    const option = amountBarChart([cent], 'months', false);
    expect(option.yAxis).toMatchObject({ minInterval: 0.01 });
    expect(option.series).toMatchObject([{ data: [0.01] }]);
  });

  it('多币种的月份翻页保留空月份和同一图例顺序，缺失金额不绘制假柱段', () => {
    const labels = ['2026-09', '2026-10'];
    const option = amountBarChart([jpy, usd], 'months', true, labels);
    expect(option.xAxis).toMatchObject({ data: labels });
    expect(option.series).toMatchObject([
      { name: 'JPY', data: [null, null], stack: 'currency' },
      { name: 'USD', data: [null, 10.1], stack: 'currency' },
    ]);
    expect(option.tooltip).toMatchObject({ trigger: 'axis', formatter: expect.any(Function) });
    const tooltip = Array.isArray(option.tooltip) ? option.tooltip[0] : option.tooltip;
    expect(tooltip?.axisPointer?.shadowStyle?.opacity).toBeLessThan(1);
  });

  it('所有币种环形图用笔数作为扇区大小，悬停以付款方式为单位', () => {
    const option = paymentCountPie(methodDistribution([jpy, usd]));
    expect(option.series).toMatchObject([{ type: 'pie', data: [{ name: 'Bank', value: 1 }, { name: 'Wise', value: 1 }] }]);
    expect(option.tooltip).toMatchObject({ trigger: 'item', formatter: expect.any(Function) });
  });

  it('单币种柱图与环图也使用原币浮窗，避免重复显示系列名称和币种', () => {
    expect(amountBarChart([usd], 'months', false).tooltip).toMatchObject({ trigger: 'axis', formatter: expect.any(Function) });
    expect(paymentMethodPie(usd).tooltip).toMatchObject({ trigger: 'item', formatter: expect.any(Function) });
  });

  it('stacks currency series by month and uses exact decimals for tooltip text', () => {
    const { series, xAxis } = amountBarChart([jpy, usd], 'months', true);
    expect(xAxis).toMatchObject({ data: ['2026-10', '2026-11'] });
    if (!Array.isArray(series)) throw new Error('Expected one series per currency');
    const [jpyBars, usdBars] = series;
    expect(jpyBars).toMatchObject({ type: 'bar', name: 'JPY', stack: 'currency', data: [null, 90071992547409.94] });
    expect(usdBars).toMatchObject({ type: 'bar', name: 'USD', stack: 'currency', data: [10.1, null] });
    expect(amountBarChart([usd], 'months', false).series).toMatchObject([{ type: 'bar', name: 'USD' }]);
    expect(jpyBars.tooltip?.valueFormatter?.(90071992547409.94, 1)).toBe('JPY 90071992547409.93');
    expect(usdBars.tooltip?.valueFormatter?.(10.1, 0)).toBe('USD 10.10');
    expect(usdBars.tooltip?.valueFormatter?.(null, 1)).toBe('—');
  });

  it('keeps exact values in the single currency pie and stacks the all currency method chart', () => {
    const pieSeries = paymentMethodPie(jpy).series;
    if (!Array.isArray(pieSeries)) throw new Error('Expected the payment method pie series');
    expect(pieSeries[0].tooltip?.valueFormatter?.(90071992547409.94, 0)).toBe('JPY 90071992547409.93');

    const stackedMethods = amountBarChart([jpy, usd], 'methods', true);
    expect(stackedMethods.xAxis).toMatchObject({ data: ['Bank', 'Wise'] });
    expect(stackedMethods.series).toMatchObject([{ name: 'JPY', stack: 'currency', data: [null, 90071992547409.94] },
      { name: 'USD', stack: 'currency', data: [10.1, null] }]);
  });
});
