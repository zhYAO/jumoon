import { useAccess } from '@umijs/max';
import { lazy, Suspense, useState } from 'react';
import { Button, Select, Space } from 'antd';
import dayjs from 'dayjs';
import { BeijingDatePicker } from '@/shared/components/BeijingDatePicker';
import { formatBeijingTime } from '@/shared/utils/beijingTime';
import { financeQueries, paidKeywordMaxLength, type Payment } from '@/domains/finance/queries';
import { ProjectFilters, useFinanceQuery } from './FinanceQuery';
import { DeletePayment } from './DeletePayment';
import PaymentAttachment from './PaymentAttachment';
import PaymentResults from './PaymentResults';
import PaymentSearch from './PaymentSearch';
import styles from './index.less';

const PaymentExcelDialog = lazy(() => import('./PaymentExcelDialog'));
export default function PaidPayments({ open }: { open: (id: number) => void }) {
  const access = useAccess();
  const [exporting,setExporting] = useState(false);
  const { data, filterData, change: apply, params, refresh, loading, errorFeedback } = useFinanceQuery(financeQueries.payments, 'paid');
  const change = (values: Record<string, string | number | null>, reset?: boolean) => apply({ ...values, view: 'paid' }, reset);
  const current = Number(params.get('pageNo') || 1);
  function deleted() {
    if (data?.list.length === 1 && current > 1) change({ pageNo: current - 1 });
    // The last settlement may have removed the selected currency from the catalog.
    else if (data?.total === 1 && params.has('currency') && data.currency !== 'all') change({ currency: 'all' });
    else refresh();
  }
  const projects = new Map(data?.projects.map(p => [p.id, p.name]));
  const project = data?.projectId === 'all' ? '所有项目' : projects.get(data?.projectId ?? 0);
  const currency = data?.currency === 'all' ? '所有币种' : data?.currency;
  return <>
    <ProjectFilters catalog={filterData} change={change} alwaysVisible>
      <label>付款方式<Select aria-label="付款方式" placeholder="全部方式" disabled={!filterData} allowClear
        value={params.get('method') || undefined} options={filterData?.methods.map(value => ({ value }))}
        onChange={value => change({ method: value ?? null })} /></label>
      <label>完成时间<BeijingDatePicker aria-label="完成时间" value={params.get('paidOn') ? dayjs.utc(params.get('paidOn')) : null}
        onChange={value => change({ paidOn: value?.format('YYYY-MM-DD') ?? null })} /></label>
      <PaymentSearch name="搜索付款记录" placeholder="申请编号 / 达人" value={params.get('keyword') || ''}
        maxLength={paidKeywordMaxLength} apply={keyword => change({ keyword })} />
    </ProjectFilters>
    <PaymentResults<Payment>
      title="已付款明细" description={[project, currency, '已付款'].filter(Boolean).join(' · ')}
      actions={access.canExportPayments && <Button disabled={!data} onClick={() => setExporting(true)}>导出付款明细表</Button>}
      label="已付款列表" className={styles.paidRows}
      loading={loading} error={errorFeedback} emptyText="暂无已付款记录"
      rows={data?.list} total={data?.total} current={current} onPageChange={pageNo => change({ pageNo })}
      columns={[
        { title: '申请编号', dataIndex: 'applicationNo' }, { title: '项目名称', render: (_, row) => projects.get(row.projectId) },
        { title: '达人', dataIndex: 'creatorName' }, { title: '发起人', dataIndex: 'applicant' },
        { title: '付款方式', dataIndex: 'method' }, { title: '付款金额', align: 'right', render: (_, row) => `${row.currency} ${row.amount}` },
        { title: '完成时间', render: (_, row) => formatBeijingTime(row.paidAt) },
        { title: '付款凭证', render: (_, row) => row.hasReceipt && row.requestId
          ? <PaymentAttachment id={row.requestId} purpose="receipt" size="small">查看凭证</PaymentAttachment> : '未上传' },
        { title: '操作', align: 'right', render: (_, row) => row.requestId && <Space size={0}>
          <Button type="link" size="small" onClick={() => open(row.requestId!)}>查看</Button>
          <DeletePayment row={row} refresh={deleted} />
        </Space> },
      ]}
    />
    {data && exporting && <Suspense fallback={null}><PaymentExcelDialog mode="export" project={project} close={() => setExporting(false)} filters={{ view:'paid',projectId:data.projectId ?? undefined,
      currency:data.currency ?? undefined,method:params.get('method') || undefined,keyword:params.get('keyword') || undefined,paidOn:params.get('paidOn') || undefined }} /></Suspense>}
  </>;
}
