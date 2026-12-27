import { useDialogFocus } from '@/shared/hooks/useDialogFocus';
import { Alert, Button, Form, Input, Modal, Select, Spin, Table, Tag } from 'antd';
import type { Dayjs } from 'dayjs';
import { BeijingDatePicker } from '@/shared/components/BeijingDatePicker';
import { beijingDateRange, beijingNow, formatBeijingTime } from '@/shared/utils/beijingTime';
import { useState } from 'react';
import { IdentityCell } from '@/domains/iam/components/IdentityCell';
import { TableText } from '@/shared/components/TableText';
import { operateLogService, type OperateLogPageQuery } from '@/domains/iam/services/operateLogService';
import type { SysOperateLog } from '@/domains/iam/types';
import { ListPagination } from '@/shared/components/ListPagination';
import { PageLayout } from '@/shared/components/PageLayout';
import { DEFAULT_PAGE_SIZE } from '@/shared/constants/pagination';
import { useReadQuery } from '@/shared/hooks/useReadQuery';
import styles from './index.less';

type Filters = Pick<OperateLogPageQuery, 'actor' | 'module' | 'success'> & {
  period: number;
  range?: [Dayjs, Dayjs];
};

function timeWindow(filters: Filters) {
  if (filters.period === 0 && filters.range) return beijingDateRange(...filters.range);
  const today = beijingNow();
  return beijingDateRange(today.subtract(filters.period - 1, 'day'), today);
}

const initialFilters: Filters = { period: 7 };
const resultLabel = (code: number) => code === 0 ? '成功' : '失败';

// Fetch the detail again on open so that a revoked viewer cannot open it from cached list data.
function EventDetail({ row, onClose }: { row: SysOperateLog; onClose: () => void }) {
  useDialogFocus();
  const { result, retry } = useReadQuery(operateLogService.get, row);
  const detail = 'data' in result ? result.data : undefined;
  return <Modal open centered width={662} title={row.actionName} className="jumoon-dialog" onCancel={onClose}
    footer={<Button type="primary" onClick={onClose}>关闭</Button>}>
    <p className="jumoon-dialog-hint">操作日志详情</p>
    {result.loading && <Spin />}
    {'error' in result && <Alert type="error" message={result.error} action={<Button onClick={retry}>重试</Button>} />}
    {detail && <dl className={styles.detail}>
      {Object.entries({ 操作人: detail.userEmail, 模块: detail.module,
        ...(row.moduleCode === 'payment' ? { 付款申请编号: detail.target } : { 操作对象: detail.target }),
        ...(detail.projectName ? { 当前关联项目: detail.projectName } : {}),
        操作结果: resultLabel(detail.resultCode), 时间: formatBeijingTime(detail.createdAt),
        ...(row.moduleCode === 'payment' && !detail.changes ? {} : { 变更内容: detail.changes ?? '此历史记录未保存变更内容。' }),
      }).map(([key, value]) =>
          <div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}
    </dl>}
  </Modal>;
}

export default function SystemOperateLogPage() {
  const [form] = Form.useForm<Filters>();
  const period = Form.useWatch('period', form);
  const [query, setQuery] = useState<OperateLogPageQuery & { pageNo: number; pageSize: number }>(() => ({ ...timeWindow(initialFilters), pageNo: 1, pageSize: DEFAULT_PAGE_SIZE }));
  const { result, retry } = useReadQuery(operateLogService.page, query);
  const [selected, setSelected] = useState<SysOperateLog>();
  function search(filters: Filters) {
    const { actor, module, success } = filters;
    setQuery({ ...query, actor, module, success, ...timeWindow(filters), pageNo: 1 });
  }
  const page = 'data' in result ? result.data : undefined;
  return <>
    <PageLayout className="jumoon-directory" title="操作日志">
      <Form form={form} className="jumoon-directory-filters" initialValues={initialFilters} onFinish={search}>
        <Form.Item name="period"><Select aria-label="操作时间" options={[
          { value: 7, label: '操作时间 · 最近 7 天' }, { value: 30, label: '操作时间 · 最近 30 天' },
          { value: 0, label: '自定义时间' }]} /></Form.Item>
        {period === 0 && <Form.Item name="range" className={styles.range} rules={[{ required: true, message: '请选择时间范围' },
          { validator: (_, value?: [Dayjs, Dayjs]) => value && value[1].startOf('day').diff(value[0].startOf('day'), 'day') >= 90 ?
              Promise.reject(new Error('查询范围最多 90 天')) : Promise.resolve() }]}>
          <BeijingDatePicker.RangePicker /></Form.Item>}
        <Form.Item name="actor" className={styles.actor}>
          <Input allowClear aria-label="操作人" placeholder="操作人昵称或邮箱" maxLength={320} />
        </Form.Item>
        <Form.Item name="module"><Select allowClear aria-label="模块" placeholder="模块" options={[
          { value: 'system', label: '用户管理' }, { value: 'project', label: '项目管理' }, { value: 'payment', label: '付款管理' }]} /></Form.Item>
        <Form.Item name="success"><Select allowClear aria-label="操作结果" placeholder="操作结果" options={[
          { value: true, label: '成功' }, { value: false, label: '失败' }]} /></Form.Item>
        <div className="jumoon-directory-filter-actions"><Button type="primary" htmlType="submit">查询</Button>
          <Button onClick={() => { form.resetFields(); search(initialFilters); }}>重置</Button></div>
      </Form>
      <section className="jumoon-directory-results" aria-label="记录列表" aria-busy={result.loading}>
        <h2>记录列表</h2>
        {result.loading && <div className="jumoon-directory-loading"><Spin /></div>}
        {'error' in result && <Alert type="error" message="日志加载失败" description={result.error}
          action={<Button onClick={retry}>重试</Button>} />}
        {page && <><div className={`jumoon-table-scroll ${styles.rows}`} role="region" aria-label="操作日志" tabIndex={0}>
          <Table<SysOperateLog> tableLayout="fixed"
          rowKey={row => `${row.moduleCode ?? 'user'}:${row.id}`} dataSource={page.list}
          pagination={false} locale={{ emptyText: '暂无符合条件的操作记录' }} columns={[
            { title: '时间', dataIndex: 'createdAt', width: 180, render: value => formatBeijingTime(value) },
            { title: '操作人', dataIndex: 'userEmail', width: '24%',
              render: (email: string, row) => <IdentityCell nickname={row.userNickname} email={email} /> },
            { title: '操作', dataIndex: 'actionName', width: 150, render: value => <TableText>{value}</TableText> },
            { title: '模块', dataIndex: 'module', width: 120, render: value => <TableText>{value}</TableText> },
            { title: '操作对象', dataIndex: 'target', render: value => <TableText>{value || '—'}</TableText> },
            { title: '结果', dataIndex: 'resultCode', width: 95, render: code => <Tag bordered={false} color={code === 0 ? 'success' : 'error'}>{resultLabel(code)}</Tag> },
            { title: '详情', width: 100, render: (_, row) => <Button type="link" onClick={() => setSelected(row)}>查看</Button> },
          ]} /></div>
          <ListPagination current={query.pageNo} total={page.total}
            pageSize={query.pageSize} onChange={(pageNo, pageSize) => setQuery({ ...query, pageNo, pageSize })} /></>}
      </section>
    </PageLayout>
    {selected && <EventDetail row={selected} onClose={() => setSelected(undefined)} />}
  </>;
}
