import type { BarSeriesOption, PieSeriesOption } from 'echarts/charts';
import type { GridComponentOption, LegendComponentOption, TooltipComponentOption } from 'echarts/components';
import type { ComposeOption } from 'echarts/core';
import type { Summary } from '@/domains/finance/queries';

export type DashboardChartOption = ComposeOption<
  | BarSeriesOption
  | PieSeriesOption
  | GridComponentOption
  | LegendComponentOption
  | TooltipComponentOption
>;

type CurrencyTotals = Summary['byCurrency'][number];

const chartColors = ['#665282', '#9584b7', '#418784', '#bc845b', '#4c6895', '#966379', '#587345', '#985448', '#476e72'];

function baseChartOption(partial: DashboardChartOption): DashboardChartOption {
  return {
    textStyle: { color: '#475467', fontFamily: 'inherit' },
    grid: { left: 48, right: 16, top: 32, bottom: 32, containLabel: true },
    tooltip: { trigger: 'axis' },
    ...partial,
  };
}

function amountTooltip(currency: string, amounts: (string | undefined)[]) {
  // The chart scale uses numbers. The tooltip retains the server's decimal string.
  return (_value: unknown, index: number) => amounts[index] == null ? '—' : `${currency} ${amounts[index]}`;
}

export function amountBarChart(groups: CurrencyTotals[], field: 'months' | 'methods', stackByCurrency: boolean): DashboardChartOption {
  const categories = Array.from(new Set(groups.flatMap(group => group[field].map(point => point.name)))).sort();
  return baseChartOption({
    color: chartColors,
    xAxis: { type: 'category', data: categories },
    yAxis: { type: 'value' },
    ...(stackByCurrency ? { grid: { left: 48, right: 16, top: 20, bottom: 54, containLabel: true }, legend: { type: 'scroll', bottom: 0 } } : {}),
    series: groups.map(group => {
      const amountsByCategory = new Map(group[field].map(point => [point.name, point.amount]));
      const amounts = categories.map(category => amountsByCategory.get(category));
      return {
        type: 'bar', name: group.currency, barMaxWidth: 48,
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
    tooltip: { trigger: 'item' },
    legend: { bottom: 0 },
    series: [{
      type: 'pie', radius: ['48%', '68%'], label: { show: false },
      data: group.methods.map(method => ({ name: method.name, value: Number(method.amount) })),
      tooltip: { valueFormatter: amountTooltip(group.currency, group.methods.map(method => method.amount)) },
    }],
  });
}
