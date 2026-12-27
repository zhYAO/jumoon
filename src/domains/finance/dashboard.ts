import type { CurrencySummary } from './queries';

type Months = CurrencySummary['months'];

const preferredCurrencies = ['CNY', 'USD', 'EUR'];

export function dashboardCurrencies(currencies: readonly string[]) {
  return [
    ...preferredCurrencies.filter(code => currencies.includes(code)),
    ...currencies.filter(code => !preferredCurrencies.includes(code)),
  ];
}

function monthIndex(month: string) {
  const [year, number] = month.split('-').map(Number);
  return year * 12 + number - 1;
}

// 所有币种共用一个连续的自然月坐标。只对齐月份，不合计不同币种的金额。
export function monthRange(names: string[]) {
  if (!names.length) return [];
  let start = monthIndex(names[0]);
  let end = start;
  for (const name of names) {
    const index = monthIndex(name);
    start = Math.min(start, index);
    end = Math.max(end, index);
  }
  return Array.from({ length: end - start + 1 }, (_, n) => {
    const index = start + n;
    return String(Math.floor(index / 12)).padStart(4, '0') + '-' + String(index % 12 + 1).padStart(2, '0');
  });
}

export function monthlySeries(data: Months): Months {
  const values = new Map(data.map(point => [point.name, point.amount]));
  return monthRange([...values.keys()]).map(name => ({ name, amount: values.get(name) ?? '0.00' }));
}

export const monthSize = 10;
export const methodSize = 4;

export function visibleMonths<T>(months: T[], page: number) {
  const end = months.length - (Math.ceil(months.length / monthSize) - page) * monthSize;
  return months.slice(Math.max(0, end - monthSize), end);
}

export function monthPeriod(months: string[]) {
  return months.length > 1 ? months[0] + ' 至 ' + months.at(-1) : months[0] ?? '';
}

// 选项和柱图都从末月向前分组，确保最早一页只有剩余月份。
export function monthPages(months: string[]) {
  const pages = Math.ceil(months.length / monthSize);
  return Array.from({ length: pages }, (_, index) => {
    const value = pages - index;
    return { value, label: monthPeriod(visibleMonths(months, value)) };
  });
}

// SQL 的 NUMERIC 以两位小数字符串传递。图表刻度可近似，表格合计和占比按整数分计算。
function cents(amount: string) {
  const [whole, fraction = ''] = amount.split('.');
  return BigInt(whole + fraction.padEnd(2, '0'));
}

export function subtotal(entries: readonly { amount: string }[]) {
  const total = entries.reduce((sum, entry) => sum + cents(entry.amount), BigInt(0));
  const digits = String(total).padStart(3, '0');
  return digits.slice(0, -2) + '.' + digits.slice(-2);
}

// 按一位小数显示，但只有真正为零或占全部时才显示 0% 或 100%。
function percentage(part: bigint, total: bigint): number | '<0.1' | '>99.9' {
  if (!total) return 0;
  const rounded = Number((part * BigInt(1000) + total / BigInt(2)) / total) / 10;
  if (part > 0 && rounded === 0) return '<0.1';
  if (part < total && rounded === 100) return '>99.9';
  return rounded;
}

export function share(amount: string, total: string) {
  return percentage(cents(amount), cents(total));
}

export function rankedMethods(group: CurrencySummary) {
  return [...group.methods].sort((a, b) => Number(cents(b.amount) - cents(a.amount)));
}

export type CurrencyAmount = Pick<CurrencySummary, 'currency'> & { amount: string };
export type MethodDistribution = { name: string; count: number; amounts: CurrencyAmount[]; percent: ReturnType<typeof percentage> };

export function methodDistribution(groups: CurrencySummary[]): MethodDistribution[] {
  const methods = new Map<string, MethodDistribution>();
  let total = 0;
  for (const { currency, methods: entries } of groups) {
    for (const { name, count, amount } of entries) {
      const method = methods.get(name) ?? { name, count: 0, amounts: [], percent: 0 };
      method.count += count;
      method.amounts.push({ currency, amount });
      methods.set(name, method);
      total += count;
    }
  }
  return [...methods.values()]
    .map(method => ({ ...method, percent: percentage(BigInt(method.count), BigInt(total)) }))
    .sort((a, b) => b.count - a.count || a.name.localeCompare(b.name, 'zh-CN'));
}
