import { describe, expect, it } from 'vitest';
import { dashboardCurrencies, methodDistribution, monthPages, monthRange, monthlySeries, rankedMethods, share, subtotal, visibleMonths } from '@/domains/finance/dashboard';
import { formatAmount, paymentDependents } from '@/domains/finance/paymentDraft';

describe('财务看板', () => {
  it('筛选优先展示当前项目可用的人民币、美元、欧元，保留其他币种顺序', () => {
    const source = Object.freeze(['AUD', 'CAD', 'CNY', 'EUR', 'GBP', 'HKD', 'JPY', 'SGD', 'USD']);
    expect(dashboardCurrencies(source)).toEqual(['CNY', 'USD', 'EUR', 'AUD', 'CAD', 'GBP', 'HKD', 'JPY', 'SGD']);
    expect(dashboardCurrencies(['CAD', 'EUR', 'JPY', 'USD'])).toEqual(['USD', 'EUR', 'CAD', 'JPY']);
    expect(dashboardCurrencies(['JPY'])).toEqual(['JPY']);
    expect(dashboardCurrencies([])).toEqual([]);
  });

  it('多币种按最早到最晚月份对齐，重合月份只出现一次', () => {
    expect(monthRange([])).toEqual([]);
    const range = monthRange(['2026-03', '2025-05', '2026-03', '2025-11']);
    expect(visibleMonths(range, 1)).toEqual(['2025-05']);
    expect(visibleMonths(range, 2)).toEqual([
      '2025-06', '2025-07', '2025-08', '2025-09', '2025-10', '2025-11', '2025-12', '2026-01', '2026-02', '2026-03',
    ]);
  });

  it.each(Array.from({ length: 122 }, (_, i) => i))('%i 个月从最近时段起可跳转，各时段连续无重叠', count => {
    const months = monthRange(['2016-12', '2026-12']).slice(0, count);
    const pages = monthPages(months);
    expect(pages).toHaveLength(Math.ceil(count / 10));
    expect(pages.map(p => p.value)).toEqual(Array.from({ length: pages.length }, (_, i) => pages.length - i));
    const windows = pages.map(({ value, label }) => {
      const slice = visibleMonths(months, value);
      expect(slice).toHaveLength(value === 1 ? count % 10 || 10 : 10);
      expect(label).toBe(slice.length === 1 ? slice[0] : slice[0] + ' 至 ' + slice.at(-1));
      return slice;
    });
    expect(windows.reverse().flat()).toEqual(months);
  });

  it('跨年时段按最近十个月向前划分，最早一页显示剩下的八个月', () => {
    expect(monthPages(monthRange(['2023-01', '2026-12']))).toEqual([
      { value: 5, label: '2026-03 至 2026-12' }, { value: 4, label: '2025-05 至 2026-02' },
      { value: 3, label: '2024-07 至 2025-04' }, { value: 2, label: '2023-09 至 2024-06' },
      { value: 1, label: '2023-01 至 2023-08' },
    ]);
  });

  it('中间整页都没有付款时仍保留每个月，全部分页金额对得上原始分币种合计', () => {
    const paid = [{ name: '2024-06', amount: '0.01' }, { name: '2026-02', amount: '16927.74' }];
    const months = monthlySeries(paid);
    const sums = monthPages(months.map(m => m.name)).map(({ value, label }) =>
      ({ name: label, amount: subtotal(visibleMonths(months, value)) }));
    expect(sums).toEqual([
      { name: '2025-05 至 2026-02', amount: '16927.74' },
      { name: '2024-07 至 2025-04', amount: '0.00' },
      { name: '2024-06', amount: '0.01' },
    ]);
    expect(subtotal(sums)).toEqual(subtotal(paid));
  });

  it('所有币种按付款笔数排序和计算占比，按币种保留该方式的原始金额', () => {
    const groups = [
      { currency: 'JPY', total: '90071992547409.93', count: 1, months: [], methods: [
        { name: 'Bank', count: 1, amount: '90071992547409.93' },
      ] },
      { currency: 'USD', total: '3.30', count: 5, months: [], methods: [
        { name: 'Bank', count: 1, amount: '1.10' }, { name: 'Wise', count: 4, amount: '2.20' },
      ] },
    ];
    expect(methodDistribution(groups)).toEqual([
      { name: 'Wise', count: 4, percent: 66.7, amounts: [{ currency: 'USD', amount: '2.20' }] },
      { name: 'Bank', count: 2, percent: 33.3, amounts: [
        { currency: 'JPY', amount: '90071992547409.93' }, { currency: 'USD', amount: '1.10' },
      ] },
    ]);
    expect(methodDistribution([groups[1]])[0].percent).toBe(80);
    expect(methodDistribution([])).toEqual([]);
  });

  it('从最近十个月开始，跨年补齐空月份，最早一页只显示余数', () => {
    const months = monthlySeries([{ name: '2024-01', amount: '100.00' }, { name: '2026-02', amount: '1.20' }]);
    expect(months).toHaveLength(26);
    expect(visibleMonths(months, 1)).toHaveLength(6);
    expect(visibleMonths(months, 1)[1]).toEqual({ name: '2024-02', amount: '0.00' });
    const recent = visibleMonths(months, 3);
    expect(recent.map(point => point.name)).toEqual([
      '2025-05', '2025-06', '2025-07', '2025-08', '2025-09', '2025-10', '2025-11', '2025-12', '2026-01', '2026-02',
    ]);
    expect(subtotal(recent)).toBe('1.20');
    expect([1, 2, 3].flatMap(page => visibleMonths(months, page))).toEqual(months);
    expect(monthlySeries([])).toEqual([]);
  });

  it('整页、单月及金额超过安全整数范围时小计精确到分', () => {
    const data = [{ name: '2025-12', amount: '90071992547409.93' }, { name: '2026-05', amount: '0.18' }];
    expect(visibleMonths([data[0]], 1)).toEqual([data[0]]);
    expect(visibleMonths(monthlySeries(data), 1)).toHaveLength(6);
    expect(formatAmount(subtotal(data))).toBe('90,071,992,547,410.11');
    expect(formatAmount('800')).toBe('800.00');
    expect(formatAmount('1000.1')).toBe('1,000.10');
  });

  it('付款方式按全量金额排序，分页不修改原数据，按全月总额计算占比', () => {
    const methods = ['0.05', '0.10', '0.20', '0.05', '0.20'].map((amount, i) => ({ name: String(i), amount, count: 1 }));
    const sorted = rankedMethods({ currency: 'USD', total: '0.60', count: 5, months: [], methods });
    expect(sorted.map(m => m.name)).toEqual(['2', '4', '1', '0', '3']);
    expect(methods[0].name).toBe('0');
    expect(share(sorted[0].amount, '0.60')).toBe(33.3);
    expect(share('0.01', '0.16')).toBe(6.3);
    expect(share('0.00', '0.00')).toBe(0);
  });

  it('微小的金额和笔数占比不能被舍入成完全没有或占全部', () => {
    expect(share('11.25', '196086.68')).toBe('<0.1');
    expect(share('196075.43', '196086.68')).toBe('>99.9');
    expect(share('0.00', '1.00')).toBe(0);
    expect(share('1.00', '1.00')).toBe(100);
    expect(share('0.01', '20.00')).toBe(0.1);
    const methods = [{ name: 'A', count: 9999, amount: '9999.00' }, { name: 'B', count: 1, amount: '1.00' }];
    const entries = methodDistribution([{ currency: 'USD', total: '10000.00', count: 10000, methods, months: [] }]);
    expect(entries.map(it => it.percent)).toEqual(['>99.9', '<0.1']);
  });
});

describe('付款表单关联字段', () => {
  it('切换项目清空达人相关资料，选达人同时默认收款人', () => {
    const previous = { creatorName: 'A', payeeName: 'B', payeeInfo: '原账号', attachment: '旧图', country: '美国',
      cooperationDate: '2026-11-01', cooperationCompletedDate: '2026-11-19', amount: '8.00' };
    expect({ ...previous, ...paymentDependents({ projectId: 12 }) }).toStrictEqual({
      creatorName: undefined, payeeName: undefined, payeeInfo: '', attachment: undefined, country: '',
      cooperationDate: null, cooperationCompletedDate: null, amount: '8.00',
    });
    expect({ ...previous, ...paymentDependents({ creatorName: 'C' }) }).toMatchObject({
      payeeName: 'C', payeeInfo: '', country: '', attachment: undefined, amount: '8.00',
    });
  });
  it('更换收款人只清空收款信息，编辑其他字段时保留关联', () => {
    expect(paymentDependents({ payeeName: 'B' })).toEqual({ payeeInfo: '' });
    expect(paymentDependents({ remark: '补充' })).toBeUndefined();
  });
});
