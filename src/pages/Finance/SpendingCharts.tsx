import { Button, Select, Tooltip } from 'antd';
import { useMemo, useState } from 'react';
import { amountBarChart, chartColors, paymentCountPie, paymentMethodPie } from '@/domains/finance/charts/chartOptions';
import { DashboardChart } from '@/domains/finance/charts/DashboardChart';
import {
  methodDistribution, methodSize, monthlySeries, monthPages, monthPeriod, monthSize, rankedMethods, share, subtotal, visibleMonths,
  type MethodDistribution,
} from '@/domains/finance/dashboard';
import { formatAmount } from '@/domains/finance/paymentDraft';
import type { CurrencySummary } from '@/domains/finance/queries';
import styles from './dashboard.less';

function Pager({ count, perPage, page, change, months }: {
  count: number; perPage: number; page: number; change: (page: number) => void; months?: string[];
}) {
  const pages = Math.ceil(count / perPage);
  const unit = months ? '个月' : '种';
  const ranges = useMemo(() => months && monthPages(months), [months]);
  return <footer className={styles.pager}>
    <span>共 {count} {unit}{pages > 1 && `，每页 ${perPage} ${unit}`}</span>
    {pages > 1 && <div>
      <Button size="small" disabled={page === 1} onClick={() => change(page - 1)}>{months ? '更早' : '上一页'}</Button>
      {ranges ? <Select className={styles.monthSelect} size="small" aria-label="跳转月份范围"
        value={page} options={ranges} onChange={change} popupMatchSelectWidth={180}
        labelRender={() => page + ' / ' + pages} />
        : <span aria-live="polite">{page} / {pages}</span>}
      <Button size="small" disabled={page === pages} onClick={() => change(page + 1)}>{months ? '更近' : '下一页'}</Button>
    </div>}
  </footer>;
}

type ChartProps = {
  groups: CurrencySummary[];
  single?: CurrencySummary;
  months: string[];
  count: number;
  select: (code: string) => void;
};

function MonthChart({ groups, single, months, select }: ChartProps) {
  const [page, setPage] = useState(() => Math.ceil(months.length / monthSize));
  const labels = useMemo(() => visibleMonths(months, page), [months, page]);
  const values = useMemo(() => single ? visibleMonths(monthlySeries(single.months), page) : [], [single, page]);
  const empty = !groups.some(group => group.months.some(point => labels.includes(point.name)));
  const option = useMemo(() => single ? amountBarChart([{ ...single, months: values }], 'months', false)
    : amountBarChart(groups, 'months', true, labels), [groups, single, labels, values]);
  return <section className="jumoon-card">
    <h3>月度已付支出<small>{single?.currency ?? '所有币种'}</small></h3>
    <p aria-live="polite">{monthPeriod(labels)} · {single
      ? `小计 ${single.currency} ${formatAmount(subtotal(values))}` : '按原币金额堆叠，未折算汇率'}
      {empty && ' · 本期无已付款记录'}</p>
    {single ? <div className={styles.months}>
      <DashboardChart height={223} option={option} />
      <table aria-label="月度已付支出">
        <thead><tr><th scope="col">月份</th><th scope="col">金额</th></tr></thead>
        <tbody>{values.map(({ name, amount }) =>
          <tr key={name}><th scope="row">{name}</th><td>{Number(amount) >= 1000000
            ? <Tooltip title={formatAmount(amount)} trigger={['hover', 'focus']}>
              <span tabIndex={0}>{(Number(amount) / 10000).toFixed(2)} 万</span>
            </Tooltip>
            : formatAmount(amount)}</td></tr>)}</tbody>
      </table>
    </div> : <>
      <DashboardChart height={224} option={option} />
      <ul className={styles.legend} aria-label="月度支出币种图例">
        {groups.map(({ currency, total, count, months: amounts }, index) =>
          <li key={currency}>
            <Tooltip trigger={['hover', 'focus']} title={<>
              <strong>{currency} · 全部月份 {count} 笔 · {formatAmount(total)}</strong>
              {labels.map(name => <div key={name}>{name}　{formatAmount(amounts.find(v => v.name === name)?.amount ?? '0')}</div>)}
            </>}>
              <button type="button" onClick={() => select(currency)} aria-label={`查看 ${currency}，全部月份合计 ${formatAmount(total)}`}>
                <i style={{ backgroundColor: chartColors[index % chartColors.length] }} />
                {currency}
              </button>
            </Tooltip>
          </li>)}
      </ul>
    </>}
    <Pager months={months} count={months.length} perPage={monthSize} page={page} change={setPage} />
  </section>;
}

function MethodChart({ groups, single, count }: ChartProps) {
  const [page, setPage] = useState(1);
  const { methods, option } = useMemo(() => {
    if (!single) {
      const methods = methodDistribution(groups);
      return { methods, option: paymentCountPie(methods) };
    }
    const ranked = rankedMethods(single);
    const methods: MethodDistribution[] = ranked.map(({ name, amount, count }) => ({
      name, count, amounts: [{ currency: single.currency, amount }], percent: share(amount, single.total),
    }));
    return { methods, option: paymentMethodPie({ ...single, methods: ranked }) };
  }, [groups, single]);
  const start = (page - 1) * methodSize;
  return <section className="jumoon-card">
    <h3>付款方式分布<small>{single?.currency ?? '所有币种'}</small></h3>
    <p>全部月份 · 按{single ? '已付金额' : '付款笔数'}计算占比</p>
    <div className={styles.distribution}>
      <span><strong>{count} 笔</strong><small>已付款</small></span>
      <DashboardChart height={137} option={option} />
    </div>
    <div className={styles.scroll}>
      <table className={styles.methods} aria-label="付款方式分布">
        <thead><tr><th>付款方式</th><th>笔数</th>{single && <th>金额</th>}<th>{single ? '占比' : '笔数占比'}</th></tr></thead>
        <tbody>{methods.slice(start, start + methodSize).map((method, index) => <tr key={method.name}>
          <th scope="row">
            <i style={{ backgroundColor: chartColors[(start + index) % chartColors.length] }} />
            {single ? method.name : <Tooltip trigger={['hover', 'focus']} title={
              method.amounts.map(({ currency, amount }) => <div key={currency}>{currency} {formatAmount(amount)}</div>)
            }><span tabIndex={0}>{method.name}</span></Tooltip>}
          </th>
          <td>{method.count}</td>{single && <td>{formatAmount(method.amounts[0].amount)}</td>}<td>{method.percent}%</td>
        </tr>)}</tbody>
      </table>
    </div>
    <Pager count={methods.length} perPage={methodSize} page={page} change={setPage} />
  </section>;
}

export function SpendingCharts(props: ChartProps) {
  return <div className={styles.charts}><MonthChart {...props} /><MethodChart {...props} /></div>;
}
