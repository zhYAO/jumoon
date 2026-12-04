import { Button, Empty } from 'antd';
import { lazy, Suspense, useState } from 'react';
import { history, useAccess } from '@umijs/max';
import { financeQueries } from '@/domains/finance/queries';
import { DashboardChart } from '@/domains/finance/charts/DashboardChart';
import { baseChartOption } from '@/domains/finance/charts/chartOptions';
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
  const { data, change, feedback } = useFinanceQuery(financeQueries.summary);
  function openPayments() {
    const params = new URLSearchParams({ view: 'paid' });
    if (data?.projectId) params.set('projectId', String(data.projectId));
    if (data?.currency) params.set('currency', data.currency);
    history.push({ pathname: '/finance/payments', search: params.toString() });
  }
  return <main className={styles.page}>
    <h1>财务看板</h1><p>按项目和币种查看已付支出趋势及付款方式分布。</p>
    {data ? <>
      <ProjectFilters catalog={data} change={change} />
      <section className={styles.total}>
        <div>已付总支出<strong>{data.currency} {data.total}</strong><small>按所选币种统计已完成付款的记录</small></div>
        <Button type="primary" onPointerEnter={preparePaymentsPage} onFocus={preparePaymentsPage}
          onClick={openPayments}>查看项目付款单</Button>
      </section>
      <section className={styles.panel}>{access.canExportPayments && <Button style={{ float:'right' }} onClick={() => setExporting(true)}>导出付款明细表</Button>}<h2>项目支出分析</h2>
        <p>{[data.projects.find(p => p.id === data.projectId)?.name, data.currency, '已付款'].filter(Boolean).join(' · ')}</p>
        {data.count ? <div className={styles.charts}>
          <section><h3>月度已付支出</h3><small>按付款完成月份</small>
            <DashboardChart height={296} option={baseChartOption({ color: ['#665282'],
              xAxis: { type: 'category', data: data.months.map(m => m.name) }, yAxis: { type: 'value' },
              series: [{ type: 'bar', barMaxWidth: 48, data: data.months.map(m => Number(m.amount)) }] })} />
          </section><section><h3>付款方式分布</h3><small>按已付金额计算占比</small>
            <div className={styles.distribution}>
              <span className={styles.count}><strong>{data.count} 笔</strong><small>已付款</small></span>
              <DashboardChart height={296} option={baseChartOption({ color: ['#665282', '#9584b7', '#418784', '#bc845b'],
                tooltip: { trigger: 'item' }, legend: { bottom: 0 },
              series: [{ type: 'pie', radius: ['48%', '68%'], label: { show: false },
                data: data.methods.map(m => ({ name: m.name, value: Number(m.amount) })) }] })} />
            </div>
          </section>
        </div> : <Empty description={data.projects.length ? '该项目暂无已付款记录' : '暂无可访问项目'} />}
      </section>
      {exporting && <Suspense fallback={null}><ExportDialog mode="export" project={data.projects.find(p => p.id === data.projectId)?.name}
        filters={{ view:'paid',projectId:data.projectId ?? undefined,currency:data.currency ?? undefined }} close={() => setExporting(false)} /></Suspense>}
    </> : feedback}
  </main>;
}
