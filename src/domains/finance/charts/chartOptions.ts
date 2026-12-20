import type { BarSeriesOption, PieSeriesOption } from 'echarts/charts';
import type { GridComponentOption, LegendComponentOption, TooltipComponentOption } from 'echarts/components';
import type { ComposeOption } from 'echarts/core';
import type { CurrencyAmount, MethodDistribution } from '@/domains/finance/dashboard';
import { formatAmount } from '@/domains/finance/paymentDraft';
import type { Summary } from '@/domains/finance/queries';
import { colors } from '@/shared/theme';

export type DashboardChartOption = ComposeOption<
  | BarSeriesOption
  | PieSeriesOption
  | GridComponentOption
  | LegendComponentOption
  | TooltipComponentOption
>;

type CurrencyTotals = Summary['byCurrency'][number];

export const chartColors = [
  colors.chart, colors.accent, colors.gold, colors['chart-lilac'], colors['chart-teal'],
  colors['chart-rose'], colors['chart-blue'], colors.success, colors['chart-copper'],
  colors['chart-indigo'], colors['chart-sage'], colors['chart-coral'], colors['chart-ocean'],
];

function baseChartOption(partial: DashboardChartOption): DashboardChartOption {
  return {
    animationDuration: 260,
    animationDurationUpdate: 180,
    textStyle: { color: colors.muted, fontFamily: 'inherit' },
    grid: { left: 48, right: 16, top: 32, bottom: 32, containLabel: true },
    tooltip: { trigger: 'axis' },
    ...partial,
  };
}

function amountTooltip(currency: string, amounts: (string | undefined)[]) {
  // The chart scale uses numbers. The tooltip retains the server's decimal string.
  return (_value: unknown, index: number) => amounts[index] == null ? '—' : `${currency} ${amounts[index]}`;
}

function breakdown(title: string, entries: (CurrencyAmount & { color?: string })[]) {
  // 单据上的付款方式可能来自历史导入，按纯文本构造浮窗。
  const content = document.createElement('div');
  content.className = 'jumoon-chart-breakdown';
  const heading = document.createElement('strong');
  heading.textContent = title;
  content.append(heading);
  for (const { currency, amount, color } of entries) {
    const row = document.createElement('div');
    const label = document.createElement('span');
    if (color) {
      const marker = document.createElement('i');
      marker.style.backgroundColor = color;
      label.append(marker);
    }
    label.append(currency);
    const value = document.createElement('b');
    value.textContent = formatAmount(amount);
    row.append(label, value);
    content.append(row);
  }
  if (!entries.length) content.append('本月暂无已付款记录');
  return content;
}

const popup = {
  appendTo: 'body',
  backgroundColor: colors.surface,
  borderColor: colors.line,
  textStyle: { color: colors.text, fontSize: 13 },
  transitionDuration: 0,
} satisfies TooltipComponentOption;

export function amountBarChart(groups: CurrencyTotals[], field: 'months' | 'methods', stackByCurrency: boolean,
  categories = Array.from(new Set(groups.flatMap(group => group[field].map(point => point.name)))).sort(),
): DashboardChartOption {
  const byCategory = groups.map(group => new Map(group[field].map(point => [point.name, point.amount])));
  const monthLabel = (name: string) => Number(name.slice(-2)) + '月';
  return baseChartOption({
    color: chartColors,
    xAxis: { type: 'category', data: categories, show: stackByCurrency, axisTick: { show: false },
      axisLine: { lineStyle: { color: colors.line } }, axisLabel: { color: colors.muted, margin: 14 } },
    yAxis: {
      type: 'value', splitNumber: 3, minInterval: 0.01, splitLine: { lineStyle: { color: colors.line } },
      axisLabel: { formatter: (value: number) => value >= 100000000 ? value / 100000000 + ' 亿' : value >= 10000 ? value / 10000 + ' 万' : String(value) },
    },
    grid: { left: 60, right: 0, top: 28, bottom: stackByCurrency ? 40 : 21 },
    // 窄屏下月度表改为分行排列，柱图保留自己的月份坐标。
    media: field === 'months' ? [
      { query: { maxWidth: 799 }, option: {
        xAxis: { show: true, axisLabel: { formatter: monthLabel } },
        grid: { left: 48, bottom: 40 },
      } },
      { option: {
        xAxis: { show: stackByCurrency, axisLabel: { formatter: '{value}' } },
        grid: { left: 60, bottom: stackByCurrency ? 40 : 21 },
      } },
    ] : [],
    tooltip: {
      ...popup,
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: colors.chart, opacity: 0.07 } },
      formatter: params => {
        const first = Array.isArray(params) ? params[0] : params;
        if (!first) return '';
        const name = categories[first.dataIndex];
        return breakdown(name, groups.flatMap(({ currency }, index) => {
          const amount = byCategory[index].get(name);
          return amount == null ? [] : [{ currency, amount, color: chartColors[index % chartColors.length] }];
        }));
      },
    },
    series: groups.map((group, index) => {
      const amounts = categories.map(category => byCategory[index].get(category));
      return {
        type: 'bar', name: group.currency, barMaxWidth: 40,
        itemStyle: { borderRadius: stackByCurrency ? 0 : [3, 3, 0, 0] },
        ...(stackByCurrency ? { stack: 'currency', barMinHeight: 2 } : {}),
        data: amounts.map(amount => amount == null ? null : Number(amount)),
        tooltip: { valueFormatter: amountTooltip(group.currency, amounts) },
      };
    }),
  });
}

export function paymentMethodPie(group: CurrencyTotals): DashboardChartOption {
  return baseChartOption({
    color: chartColors,
    tooltip: {
      ...popup,
      trigger: 'item',
      formatter: params => {
        const item = Array.isArray(params) ? params[0] : params;
        const method = group.methods[item.dataIndex];
        return breakdown(`${method.name} · ${method.count} 笔`, [{ currency: group.currency, amount: method.amount }]);
      },
    },
    series: [{
      type: 'pie', radius: [44, 61], label: { show: false },
      itemStyle: { borderColor: colors.surface, borderWidth: 1 },
      data: group.methods.map(method => ({ name: method.name, value: Number(method.amount) })),
      tooltip: { valueFormatter: amountTooltip(group.currency, group.methods.map(method => method.amount)) },
    }],
  });
}

export function paymentCountPie(methods: MethodDistribution[]): DashboardChartOption {
  return baseChartOption({
    color: chartColors,
    tooltip: {
      ...popup,
      trigger: 'item',
      formatter: params => {
        const item = Array.isArray(params) ? params[0] : params;
        const method = methods[item.dataIndex];
        return breakdown(`${method.name} · ${method.count} 笔 · ${method.percent}%`, method.amounts);
      },
    },
    series: [{
      type: 'pie', radius: [44, 61], label: { show: false },
      itemStyle: { borderColor: colors.surface, borderWidth: 1 },
      data: methods.map(method => ({ name: method.name, value: method.count })),
    }],
  });
}
