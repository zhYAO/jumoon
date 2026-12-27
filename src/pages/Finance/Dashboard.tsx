import { Button, Empty } from 'antd';
import { Suspense, useMemo, useState } from 'react';
import { useAccess } from '@umijs/max';
import { financeQueries, type CurrencySummary } from '@/domains/finance/queries';
import { dashboardCurrencies, monthPeriod, monthRange } from '@/domains/finance/dashboard';
import { formatAmount } from '@/domains/finance/paymentDraft';
import { PageLayout } from '@/shared/components/PageLayout';
import { ProjectFilters, useFinanceQuery } from './FinanceQuery';
import { currencyFlag } from './CurrencyFlag';
import { SpendingCharts } from './SpendingCharts';
import { PaymentExcelDialog } from './dialogs';
import styles from './index.less';
import dashboard from './dashboard.less';

function ReceiptTotals({ groups, currencies }: { groups: CurrencySummary[]; currencies: string[] }) {
  const order = new Map(currencies.map((code, index) => [code, index]));
  const rank = (group: CurrencySummary) => order.get(group.currency) ?? currencies.length;
  return <div className={dashboard.receipts}>
    <span>收款总额</span>
    {groups.length <= 1
      ? <strong>{groups.length ? <>{currencyFlag(groups[0].currency)}{groups[0].currency + ' ' + formatAmount(groups[0].total)}</> : '—'}</strong>
      : <dl aria-label="分币种收款总额">
        {[...groups].sort((a, b) => rank(a) - rank(b)).map(({ currency, total }) => {
          const amount = formatAmount(total);
          const size = amount.length > 12 ? dashboard.longAmount : amount.length > 10 ? dashboard.mediumAmount : undefined;
          return <div key={currency} className={size}>
            <dt>{currencyFlag(currency)}{currency}</dt><dd>{amount}</dd>
          </div>;
        })}
      </dl>}
  </div>;
}

export default function Dashboard() {
  const access = useAccess();
  const [exporting, setExporting] = useState(false);
  const { data, filterData, change, feedback } = useFinanceQuery(financeQueries.summary);
  const catalog = filterData && { ...filterData, currencies: dashboardCurrencies(filterData.currencies) };
  const allProjects = data?.projectId === 'all';
  const project = allProjects ? '所有项目' : data?.projects.find(p => p.id === data.projectId)?.name;
  const currency = data?.currency === 'all' ? '所有币种' : data?.currency;
  const groups = data?.byCurrency;
  const single = data?.currency === 'all' ? undefined : groups?.[0];
  const months = useMemo(() => monthRange(groups?.flatMap(group => group.months.map(month => month.name)) ?? []), [groups]);
  const chooseCurrency = (code: string) => change({ currency: code });
  return <PageLayout className={styles.page} title="财务看板">
    <ProjectFilters catalog={catalog} change={change} alwaysVisible currencyIcon={currencyFlag} />
    {data && groups ? <>
      <section className={`jumoon-card ${dashboard.total}`} aria-label="付款汇总">
        <div>已付款笔数
          <strong>{data.count} 笔</strong>
          {months.length > 0 && <small>{monthPeriod(months)} · 共 {months.length} 个月 · {groups.length} 个币种</small>}
        </div>
        <ReceiptTotals groups={groups} currencies={catalog?.currencies ?? []} />
      </section>
      <section className={`jumoon-card ${dashboard.panel}`}>
        <header>
          <div><h2>{allProjects ? '支出总览' : '项目支出分析'}</h2>
            <p>{[project, currency, '已付款'].filter(Boolean).join(' · ')}</p></div>
          {access.canExportPayments && <Button disabled={!data.count} onClick={() => setExporting(true)}>导出付款明细表</Button>}
        </header>
        {groups.length ? <SpendingCharts key={data.projectId + '-' + data.currency}
          groups={groups} single={single} months={months} count={data.count} select={chooseCurrency} />
          : <Empty description={data.projects.length ? (allProjects ? '暂无已付款记录' : '该项目暂无已付款记录') : '暂无可访问项目'}>
            <Button onClick={() => change({}, true)}>重置筛选</Button>
          </Empty>}
      </section>
      {exporting && <Suspense fallback={null}><PaymentExcelDialog mode="export" project={project}
        filters={{ view: 'paid', projectId: data.projectId ?? undefined, currency: data.currency ?? undefined }} close={() => setExporting(false)} /></Suspense>}
    </> : feedback}
  </PageLayout>;
}
