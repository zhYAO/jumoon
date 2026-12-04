import type { BarSeriesOption, PieSeriesOption } from 'echarts/charts';
import type { GridComponentOption, LegendComponentOption, TooltipComponentOption } from 'echarts/components';
import type { ComposeOption } from 'echarts/core';

export type DashboardChartOption = ComposeOption<
  | BarSeriesOption
  | PieSeriesOption
  | GridComponentOption
  | LegendComponentOption
  | TooltipComponentOption
>;

export function baseChartOption(partial: DashboardChartOption): DashboardChartOption {
  return {
    textStyle: { color: '#475467', fontFamily: 'inherit' },
    grid: { left: 48, right: 16, top: 32, bottom: 32, containLabel: true },
    tooltip: { trigger: 'axis' },
    ...partial,
  };
}
