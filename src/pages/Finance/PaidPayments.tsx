import { DatePicker, Empty, Input, Select, Table } from 'antd';
import dayjs from 'dayjs';
import { financeQueries, type Payment } from '@/domains/finance/queries';
import { ProjectFilters, useFinanceQuery } from './FinanceQuery';
import styles from './index.less';

const paidTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
});
export default function PaidPayments() {
  const { data, change, params, feedback } = useFinanceQuery(financeQueries.payments);
  const project = data?.projects.find(p => p.id === data.projectId)?.name;
  return <main className={styles.page}>
    <h1>付款管理</h1><p>按项目核对付款金额与完成时间。</p>
    <div className={styles.tab}>已付款</div>
    {data ? <>
      <ProjectFilters catalog={data} change={change}>
        <label>付款方式<Select aria-label="付款方式" placeholder="全部方式" allowClear
          value={params.get('method') || undefined} options={data.methods.map(value => ({ value }))}
          onChange={value => change({ method: value ?? null })} /></label>
        <label>完成时间<DatePicker aria-label="完成时间" value={params.get('paidOn') ? dayjs(params.get('paidOn')) : null}
          onChange={value => change({ paidOn: value?.format('YYYY-MM-DD') ?? null })} /></label>
        <label>搜索<Input.Search aria-label="搜索付款记录" placeholder="申请编号 / 达人" allowClear
          defaultValue={params.get('keyword') || ''} onSearch={keyword => change({ keyword })} /></label>
      </ProjectFilters>
      <section className={styles.panel}><h2>已付款明细</h2><p>{[project, data.currency, '已付款'].filter(Boolean).join(' · ')}</p>
        <Table<Payment> rowKey="id" size="small" scroll={{ x: 820 }} dataSource={data.list}
          locale={{ emptyText: <Empty description="暂无已付款记录" /> }}
          pagination={{ current: Number(params.get('pageNo') || 1), pageSize: 20, total: data.total,
            showSizeChanger: false, showTotal: total => `共 ${total} 条记录`, onChange: pageNo => change({ pageNo }) }}
          columns={[
            { title: '申请编号', dataIndex: 'applicationNo' }, { title: '项目名称', render: () => project },
            { title: '达人', dataIndex: 'creatorName' }, { title: '发起人', dataIndex: 'applicant' },
            { title: '付款方式', dataIndex: 'method' }, { title: '付款金额', render: (_, row) => `${data.currency} ${row.amount}` },
            { title: '完成时间', render: (_, row) => paidTime.format(new Date(row.paidAt)) },
          ]} />
      </section>
    </> : feedback}
  </main>;
}
