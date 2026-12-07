import { Button, Empty } from 'antd';
import { lazy, Suspense, useMemo, useState } from 'react';
import { history, useAccess } from '@umijs/max';
import { financeQueries } from '@/domains/finance/queries';
import { DashboardChart } from '@/domains/finance/charts/DashboardChart';
import { amountBarChart, paymentMethodPie } from '@/domains/finance/charts/chartOptions';
import { PageLayout } from '@/shared/components/PageLayout';
import { ProjectFilters, useFinanceQuery } from './FinanceQuery';
import styles from './index.less';

const ExportDialog = lazy(() => import('./PaymentExcelDialog'));

function preparePaymentsPage() {
  // 浏览器空闲时预取明细页资源，金额和权限仍在实际打开时查询。
  void import(/* webpackPrefetch: true, webpackChunkName: "p__Finance__PaymentsWorkspace" */ './PaymentsWorkspace').catch(() => {});
}

export default function Dashboard() {
  const access = useAccess();
  const [exporting,setExporting] = useState(false);
  const { data, filterData, change, feedback } = useFinanceQuery(financeQueries.summary);
  const allProjects = data?.projectId === 'all';
  const allCurrencies = data?.currency === 'all';
  const project = allProjects ? '所有项目' : data?.projects.find(p => p.id === data.projectId)?.name;
  const currency = allCurrencies ? '所有币种' : data?.currency;
  const groups = data?.byCurrency;
  const multipleCurrencies = (groups?.length ?? 0) > 1;
  const chartOptions = useMemo(() => {
    if (!groups?.length) return undefined;
    return {
      months: amountBarChart(groups, 'months', multipleCurrencies),
      methods: multipleCurrencies ? amountBarChart(groups, 'methods', true) : paymentMethodPie(groups[0]),
    };
  }, [groups, multipleCurrencies]);
  function openPayments() {
    const params = new URLSearchParams({ view: 'paid' });
    if (data?.projectId) params.set('projectId', String(data.projectId));
    if (data?.currency) params.set('currency', data.currency);
    history.push({ pathname: '/finance/payments', search: params.toString() });
  }
  return <PageLayout as="main" className={styles.page} title="财务看板">
    <ProjectFilters catalog={filterData} change={change} />
    {data ? <>
      <section className={`jumoon-card ${styles.total}`}>
        <div className={styles.totalAmounts}>已付总支出
          {allCurrencies && data.byCurrency.length ? <ul className={styles.currencyTotals}>
            {data.byCurrency.map(group => <li key={group.currency}>
              <strong>{group.currency} {group.total}</strong><small>{group.count} 笔已付款</small>
            </li>)}
          </ul> : <strong>{currency && !allCurrencies && `${currency} `}{data.total}</strong>}
          <small>{allCurrencies ? '按各币种原币金额分别统计' : '按所选币种统计已完成付款的记录'}</small>
        </div>
        <Button type="primary" onPointerEnter={preparePaymentsPage} onFocus={preparePaymentsPage}
          onClick={openPayments}>{allProjects ? '查看付款单' : '查看项目付款单'}</Button>
      </section>
      <section className={`jumoon-card ${styles.panel}`}>{access.canExportPayments && <Button style={{ float:'right' }} onClick={() => setExporting(true)}>导出付款明细表</Button>}<h2>{allProjects ? '支出总览' : '项目支出分析'}</h2>
        <p>{[project, currency, '已付款'].filter(Boolean).join(' · ')}</p>
        {data.count && chartOptions ? <div className={multipleCurrencies ? `${styles.charts} ${styles.overviewCharts}` : styles.charts}>
          <section><h3>月度已付支出</h3><small>按付款完成月份</small>
            <DashboardChart height={296} option={chartOptions.months} />
          </section><section><h3>付款方式分布</h3><small>{multipleCurrencies ? '按币种和付款方式查看已付金额' : '按已付金额计算占比'}</small>
            {multipleCurrencies ? <DashboardChart height={296} option={chartOptions.methods} /> : <div className={styles.distribution}>
              <span className={styles.count}><strong>{data.count} 笔</strong><small>已付款</small></span>
              <DashboardChart height={296} option={chartOptions.methods} />
            </div>}
          </section>
        </div> : <Empty description={data.projects.length ? (allProjects ? '暂无已付款记录' : '该项目暂无已付款记录') : '暂无可访问项目'} />}
      </section>
      {exporting && <Suspense fallback={null}><ExportDialog mode="export" project={project}
        filters={{ view:'paid',projectId:data.projectId ?? undefined,currency:data.currency ?? undefined }} close={() => setExporting(false)} /></Suspense>}
    </> : feedback}
  </PageLayout>;
}
