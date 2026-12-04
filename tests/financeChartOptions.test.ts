import { describe, expect, it } from 'vitest';
import { amountBarChart, paymentMethodPie } from '@/domains/finance/charts/chartOptions';

const jpy = {
  currency: 'JPY', total: '90071992547409.93', count: 1,
  months: [{ name: '2026-11', amount: '90071992547409.93' }],
  methods: [{ name: 'Wise', amount: '90071992547409.93' }],
};
const usd = {
  currency: 'USD', total: '10.10', count: 1,
  months: [{ name: '2026-10', amount: '10.10' }],
  methods: [{ name: 'Bank', amount: '10.10' }],
};

describe('finance overview chart amounts', () => {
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
