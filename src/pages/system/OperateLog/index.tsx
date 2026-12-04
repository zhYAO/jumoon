import { useDialogFocus } from '@/shared/hooks/useDialogFocus';
import { Alert, Button, ConfigProvider, DatePicker, Form, Input, Modal, Pagination, Select, Spin, Table, Tag } from 'antd';
import dayjs, { type Dayjs } from 'dayjs';
import { useState } from 'react';
import { operateLogService, type OperateLogPageQuery } from '@/domains/iam/services/operateLogService';
import type { SysOperateLog } from '@/domains/iam/types';
import { DEFAULT_PAGE_SIZE } from '@/shared/constants/pagination';
import { useReadQuery } from '@/shared/hooks/useReadQuery';
import directory from '../User/directory.less';
import modal from '@/domains/iam/components/UserFormModal/index.less';
import styles from './index.less';

type Filters = Pick<OperateLogPageQuery, 'userEmail' | 'module' | 'success'> & {
  period: number;
  range?: [Dayjs, Dayjs];
};

function timeWindow(filters: Filters) {
  const [start, end] = filters.period === 0 && filters.range ? filters.range :
    [dayjs().subtract(filters.period - 1, 'day'), dayjs()];
  return { beginTime: start.startOf('day').toISOString(), endTime: end.endOf('day').toISOString() };
}

const initialFilters: Filters = { period: 7 };
const displayTime = (value: string) => dayjs(value).format('YYYY-MM-DD HH:mm');
const resultLabel = (code: number) => code === 0 ? '成功' : '失败';

// Fetch the detail again on open so that a revoked viewer cannot open it from cached list data.
function EventDetail({ row, onClose }: { row: SysOperateLog; onClose: () => void }) {
  useDialogFocus();
  const { result, retry } = useReadQuery(operateLogService.get, row.id);
  const detail = 'data' in result ? result.data : undefined;
  return <Modal open centered width={662} title={row.actionName} className={modal.create} onCancel={onClose}
    styles={{ mask: { backgroundColor: 'rgba(27, 33, 68, 0.36)' } }}
    footer={<Button type="primary" onClick={onClose}>关闭</Button>}>
    <p className={modal.hint}>操作日志详情</p>
    {result.loading && <Spin />}
    {'error' in result && <Alert type="error" message={result.error} action={<Button onClick={retry}>重试</Button>} />}
    {detail && <dl className={styles.detail}>
      {Object.entries({ 操作人: detail.userEmail, IP: detail.userIp ?? '未记录', 模块: detail.module,
        操作对象: detail.target, 操作结果: resultLabel(detail.resultCode), 时间: displayTime(detail.createdAt),
        变更内容: detail.changes ?? '此历史记录未保存变更内容。' }).map(([key, value]) =>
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
    const { userEmail, module, success } = filters;
    setQuery({ ...query, userEmail, module, success, ...timeWindow(filters), pageNo: 1 });
  }
  const page = 'data' in result ? result.data : undefined;
  return <ConfigProvider button={{ autoInsertSpace: false }} theme={{ token: {
    colorPrimary: '#1b2144', colorLink: '#665282', colorBorder: '#dde2eb', colorText: '#253047', controlHeight: 44, borderRadius: 6, fontFamily: 'inherit',
  } }}>
    <section className={directory.directory}>
      <header><h1>操作日志</h1><p>按时间、操作人和结果查询审计事件</p></header>
      <Form form={form} className={directory.filters} initialValues={initialFilters} onFinish={search}>
        <Form.Item name="period"><Select aria-label="操作时间" options={[
          { value: 7, label: '操作时间 · 最近 7 天' }, { value: 30, label: '操作时间 · 最近 30 天' },
          { value: 0, label: '自定义时间' }]} /></Form.Item>
        {period === 0 && <Form.Item name="range" rules={[{ required: true, message: '请选择时间范围' },
          { validator: (_, value?: [Dayjs, Dayjs]) => value && value[1].startOf('day').diff(value[0].startOf('day'), 'day') >= 90 ?
              Promise.reject(new Error('查询范围最多 90 天')) : Promise.resolve() }]}>
          <DatePicker.RangePicker /></Form.Item>}
        <Form.Item name="userEmail"><Input allowClear aria-label="操作人" placeholder="操作人" /></Form.Item>
        <Form.Item name="module"><Select allowClear aria-label="模块" placeholder="模块" options={[{ value: 'system', label: '用户管理' }]} /></Form.Item>
        <Form.Item name="success"><Select allowClear aria-label="操作结果" placeholder="操作结果" options={[
          { value: true, label: '成功' }, { value: false, label: '失败' }]} /></Form.Item>
        <div className={directory.buttons}><Button type="primary" htmlType="submit">查询</Button>
          <Button onClick={() => { form.resetFields(); search(initialFilters); }}>重置</Button></div>
      </Form>
      <section className={directory.results} aria-label="记录列表" aria-busy={result.loading}>
        <h2>记录列表</h2>
        {result.loading && <div className={directory.loading}><Spin /></div>}
        {'error' in result && <Alert type="error" message="日志加载失败" description={result.error}
          action={<Button onClick={retry}>重试</Button>} />}
        {page && <><div className={directory.rows}><Table<SysOperateLog> rowKey="id" dataSource={page.list} scroll={{ x: 1080 }}
          pagination={false} locale={{ emptyText: '暂无符合条件的操作记录' }} columns={[
            { title: '时间', dataIndex: 'createdAt', width: '15%', render: displayTime }, { title: '操作人', dataIndex: 'userEmail', width: '16%', ellipsis: true },
            { title: '昵称', dataIndex: 'userNickname', width: '10%', ellipsis: true,
              render: (_, row) => row.nicknameFromProfile ? `${row.userNickname}（当前）` : row.userNickname ?? '未记录' },
            { title: 'IP', dataIndex: 'userIp', render: value => value ?? '未记录' }, { title: '操作', dataIndex: 'actionName', width: 120, ellipsis: true },
            { title: '模块', dataIndex: 'module' }, { title: '操作对象', dataIndex: 'target', width: '14%', ellipsis: true },
            { title: '结果', dataIndex: 'resultCode', render: code => <Tag bordered={false} color={code === 0 ? 'success' : 'error'}>{resultLabel(code)}</Tag> },
            { title: '详情', width: 94, render: (_, row) => <Button type="link" onClick={() => setSelected(row)}>查看</Button> },
          ]} /></div>
          <footer><span>共 {page.total} 条</span><Pagination current={query.pageNo} total={page.total}
            pageSize={query.pageSize} showSizeChanger={false} onChange={pageNo => setQuery({ ...query, pageNo })} /></footer></>}
      </section>
    </section>
    {selected && <EventDetail row={selected} onClose={() => setSelected(undefined)} />}
  </ConfigProvider>;
}
