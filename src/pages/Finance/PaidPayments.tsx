import { Button, Select, Space } from 'antd';
import { useEffect, useState } from 'react';
import { DEFAULT_PAGE_SIZE } from '@/shared/constants/pagination';
import { useShortSelect } from '@/shared/hooks/useShortSelect';
import dayjs from 'dayjs';
import { BeijingDatePicker } from '@/shared/components/BeijingDatePicker';
import { formatBeijingTime } from '@/shared/utils/beijingTime';
import { financeQueries, paidKeywordMaxLength, type Payment } from '@/domains/finance/queries';
import { ProjectFilters, useFinanceQuery } from './FinanceQuery';
import { DeletePayment } from './DeletePayment';
import PaymentAttachment from './PaymentAttachment';
import { paymentColumns } from './PaymentColumns';
import { ExcelActions } from './ExcelActions';
import PaymentResults from './PaymentResults';
import PaymentSearch from './PaymentSearch';
import styles from './index.less';

export default function PaidPayments({ open }: { open: (id: number) => void }) {
  const methodMenu = useShortSelect();
  const { data, filterData, change: apply, params, refresh, loading, errorFeedback } = useFinanceQuery(financeQueries.payments, 'paid');
  const [resetCount, setResetCount] = useState(0);
  function change(values: Record<string, string | number | null>, reset?: boolean) {
    if (reset) setResetCount(n => n + 1);
    apply({ ...values, view: 'paid' }, reset);
  }
  const current = Number(params.get('pageNo') || 1);
  const pageSize = Number(params.get('pageSize') || DEFAULT_PAGE_SIZE);
  useEffect(() => {
    if (!data) return;
    const lastPage = Math.max(1, Math.ceil(data.total / pageSize));
    if (current > lastPage) change({ pageNo: lastPage });
  }, [current, data, pageSize]);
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
      <label>付款方式<Select {...methodMenu} aria-label="付款方式" placeholder="全部方式" disabled={!filterData} allowClear
        value={params.get('method') || undefined} options={filterData?.methods.map(value => ({ value }))}
        onChange={value => change({ method: value ?? null })} /></label>
      <label>完成时间<BeijingDatePicker aria-label="完成时间" value={params.get('paidOn') ? dayjs.utc(params.get('paidOn')) : null}
        onChange={value => change({ paidOn: value?.format('YYYY-MM-DD') ?? null })} /></label>
      <PaymentSearch key={resetCount} name="搜索付款记录" placeholder="申请编号 / 达人" value={params.get('keyword') || ''}
        maxLength={paidKeywordMaxLength} apply={keyword => change({ keyword })} />
    </ProjectFilters>
    <PaymentResults<Payment>
      title="已付款明细" description={[project, currency, '已付款'].filter(Boolean).join(' · ')}
      actions={<ExcelActions project={project} disabled={!data} saved={refresh} filters={{
        view: 'paid', projectId: data?.projectId ?? undefined, currency: data?.currency ?? undefined,
        method: params.get('method') || undefined, keyword: params.get('keyword') || undefined, paidOn: params.get('paidOn') || undefined,
      }} />}
      label="已付款列表" className={styles.paidRows}
      loading={loading} error={errorFeedback} emptyText="暂无已付款记录"
      rows={data?.list} total={data?.total} current={current} pageSize={pageSize}
      onPageChange={(pageNo, pageSize) => change({ pageNo, pageSize })}
      columns={[
        ...paymentColumns<Payment>(row => projects.get(row.projectId)),
        { title: '付款完成时间', render: (_, row) => {
          const [date, time] = formatBeijingTime(row.paidAt).split(' ');
          return <div className={styles.stacked}>{date}<small>{time}</small></div>;
        } },
        { title: '付款凭证', render: (_, row) => row.hasReceipt && row.requestId
          ? <PaymentAttachment id={row.requestId} purpose="receipt" size="small">查看凭证</PaymentAttachment> : '未上传' },
        { title: '操作', className: styles.actions, align: 'right', render: (_, row) => row.requestId && <Space size={0}>
          <Button type="link" size="small" onClick={() => open(row.requestId!)}>查看</Button>
          <DeletePayment row={row} refresh={deleted} />
        </Space> },
      ]}
    />
  </>;
}
