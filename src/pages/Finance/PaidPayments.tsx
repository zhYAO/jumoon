import { useAccess } from '@umijs/max';
import { lazy, Suspense, useState } from 'react';
const PaymentExcelDialog = lazy(() => import('./PaymentExcelDialog'));
import { Button, DatePicker, Empty, Select, Table } from 'antd';
import dayjs from 'dayjs';
import { financeQueries, type Payment } from '@/domains/finance/queries';
import { ProjectFilters, useFinanceQuery } from './FinanceQuery';
import PaymentPagination from './PaymentPagination';
import PaymentSearch from './PaymentSearch';
import styles from './index.less';

const paidTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
});
export default function PaidPayments({ open }: { open: (id: number) => void }) {
  const access = useAccess();
  const [exporting,setExporting] = useState(false);
  const { data, change: apply, params, feedback } = useFinanceQuery(financeQueries.payments);
  const change = (values: Record<string, string | number | null>, reset?: boolean) => apply({ ...values, view: 'paid' }, reset);
  const project = data?.projects.find(p => p.id === data.projectId)?.name;
  return <>
    {data ? <>
      <ProjectFilters catalog={data} change={change}>
        <label>付款方式<Select aria-label="付款方式" placeholder="全部方式" allowClear
          value={params.get('method') || undefined} options={data.methods.map(value => ({ value }))}
          onChange={value => change({ method: value ?? null })} /></label>
        <label>完成时间<DatePicker aria-label="完成时间" value={params.get('paidOn') ? dayjs(params.get('paidOn')) : null}
          onChange={value => change({ paidOn: value?.format('YYYY-MM-DD') ?? null })} /></label>
        <PaymentSearch name="搜索付款记录" placeholder="申请编号 / 达人" value={params.get('keyword') || ''}
          apply={keyword => change({ keyword })} />
      </ProjectFilters>
      <section className={styles.panel}><header>{access.canExportPayments && <Button style={{ float:'right' }} onClick={() => setExporting(true)}>导出付款明细表</Button>}<h2>已付款明细</h2><p>{[project, data.currency, '已付款'].filter(Boolean).join(' · ')}</p></header>
        <Table<Payment> rowKey="id" size="small" scroll={{ x: 820 }} dataSource={data.list}
          locale={{ emptyText: <Empty description="暂无已付款记录" /> }}
          pagination={false}
          columns={[
            { title: '申请编号', dataIndex: 'applicationNo' }, { title: '项目名称', render: () => project },
            { title: '达人', dataIndex: 'creatorName' }, { title: '发起人', dataIndex: 'applicant' },
            { title: '付款方式', dataIndex: 'method' }, { title: '付款金额', render: (_, row) => `${data.currency} ${row.amount}` },
            { title: '完成时间', render: (_, row) => paidTime.format(new Date(row.paidAt)) },
            { title: '付款凭证', render: (_, row) => row.hasReceipt && row.requestId
              ? <Button type="link" size="small" onClick={async () => {
                  const { requests, saveFile } = await import('@/domains/finance/requests');
                  saveFile(await requests.file(row.requestId!, 'receipt'));
                }}>查看凭证</Button> : '未上传' },
            { title: '操作', render: (_, row) => row.requestId && <Button type="link" size="small" onClick={() => open(row.requestId!)}>查看</Button> },
          ]} />
        <PaymentPagination current={Number(params.get('pageNo') || 1)} total={data.total} change={pageNo => change({ pageNo })} />
      </section>
      {exporting && <Suspense fallback={null}><PaymentExcelDialog mode="export" project={project} close={() => setExporting(false)} filters={{ view:'paid',projectId:data.projectId ?? undefined,
        currency:data.currency ?? undefined,method:params.get('method') || undefined,keyword:params.get('keyword') || undefined,paidOn:params.get('paidOn') || undefined }} /></Suspense>}
    </> : feedback}
  </>;
}
