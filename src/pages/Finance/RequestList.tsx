import { PlusOutlined } from '@ant-design/icons';
import { useAccess, useModel } from '@umijs/max';
import { Alert, Button, Select, Space, Tag } from 'antd';
import { Suspense, useState } from 'react';
import { requests, methods, states, type Filters, type RequestRow, type View } from '@/domains/finance/requests';
import { DEFAULT_PAGE_SIZE } from '@/shared/constants/pagination';
import { useReadQuery } from '@/shared/hooks/useReadQuery';
import { useShortSelect } from '@/shared/hooks/useShortSelect';
import { formatBeijingTime } from '@/shared/utils/beijingTime';
import type { DialogMode } from './PaymentDialog';
import { ExistingPayment, NewPayment } from './dialogs';
import { DeletePayment } from './DeletePayment';
import PaymentSearch from './PaymentSearch';
import PaymentMethodFilter from './PaymentMethodFilter';
import { paymentColumns } from './PaymentColumns';
import { ExcelActions } from './ExcelActions';
import PaymentResults from './PaymentResults';
import styles from './index.less';

type Target = { id: number; mode: Exclude<DialogMode,'create'> };

async function readPage(filters: Filters) {
  return { filters, page: await requests.page(filters) };
}

export default function RequestList({ view }: { view: View }) {
  const access = useAccess();
  const methodMenu = useShortSelect();
  const { initialState } = useModel('@@initialState');
  const [filters,setFilters] = useState<Filters>({ view, pageNo: 1, pageSize: DEFAULT_PAGE_SIZE });
  const [resetCount, setResetCount] = useState(0);
  const [creating,setCreating] = useState(false);
  const [target,setTarget] = useState<Target>();
  const { result,retry } = useReadQuery(readPage,filters);
  const data = 'data' in result && result.data.filters === filters ? result.data.page : undefined;
  if (data) {
    const lastPage = Math.max(1, Math.ceil(data.total / filters.pageSize));
    if (filters.pageNo > lastPage) setFilters({ ...filters, pageNo: lastPage });
  }
  const [lastProjects,setLastProjects] = useState(data?.projects);
  if (data && lastProjects !== data.projects) setLastProjects(data.projects);
  const projects = lastProjects || [];
  function filter(values: Partial<Filters>) { setFilters(prev => ({ ...prev,pageNo:1,...values })); }
  function close() { setTarget(undefined); setCreating(false); }
  function saved() {
    close();
    if (creating && filters.pageNo !== 1) filter({});
    else retry();
  }
  const manager = initialState?.permissionInfo?.isSuperAdmin || initialState?.permissionInfo?.roles.includes('manager');
  function buttons(row: RequestRow) {
    const own = row.applicantId === initialState?.currentUser?.id;
    const choose = (mode: Target['mode'],label: string) => <Button size="small" type="link" onClick={() => setTarget({ id:row.id,mode })}>{label}</Button>;
    return <Space size={0}>{choose('detail','查看')}
      {access.canRequestPayment && (own || manager) && ['pending','approved'].includes(row.state) && choose('withdraw','撤回')}
      {access.canRequestPayment && own && ['withdrawn','returned'].includes(row.state) && choose('resubmit',row.state === 'returned' ? '补充资料' : '修改并重提')}
      {access.canReviewPayment && row.state === 'pending' && choose('review','审批')}
      {access.canReviewPayment && row.state === 'approved' && choose('pay','登记付款')}
      <DeletePayment row={row} refresh={retry} /></Space>;
  }
  const fields = {
    search: <PaymentSearch key={'search' + resetCount} name="搜索付款申请" value={filters.keyword}
      placeholder={view === 'mine' ? '申请编号 / 达人' : '申请编号 / 达人 / 发起人'} apply={keyword => filter({ keyword })} />,
    project: <label key="project">项目<Select showSearch optionFilterProp="label" aria-label="项目" value={filters.projectId ?? 'all'} onChange={value => filter({ projectId: typeof value === 'number' ? value : undefined })}
        options={[{ value:'all',label:'所有项目' }, ...projects.map(p => ({ value:p.id,label:p.name }))]} /></label>,
    state: <label key="state">申请状态<Select aria-label="申请状态" allowClear placeholder={view === 'queue' ? '全部待办' : '全部状态'} value={filters.state}
        options={Object.entries(states).filter(([k]) => view !== 'queue' || k === 'approved' || k === 'pending').map(([value,label]) => ({ value,label }))}
        onChange={state => filter({ state })} /></label>,
    method: view === 'queue' ? <div key="method" className={styles.filterField}><span>付款方式</span>
      <PaymentMethodFilter value={filters.method} apply={method => filter({ method })} /></div> : <label key="method">付款方式<Select {...methodMenu} aria-label="付款方式" allowClear placeholder="全部方式" value={filters.method}
        options={methods.map(value => ({ value }))} onChange={method => filter({ method })} /></label>,
  };
  return <>
    {access.canRequestPayment && <Button icon={<PlusOutlined />} className={styles.newRequest} type="primary" disabled={!data} onClick={() => setCreating(true)}>发起付款申请</Button>}
    <section className={`jumoon-card ${styles.filters}`} aria-label="查询条件">
      {view === 'mine' ? [fields.search, fields.project, fields.state, fields.method]
        : view === 'queue' ? [fields.method, fields.state, fields.project, fields.search]
        : [fields.project, fields.state, fields.method, fields.search]}
      <Button onClick={() => { setResetCount(n => n + 1); setFilters({ view, pageNo: 1, pageSize: filters.pageSize }); }}>重置</Button>
    </section>
    <PaymentResults<RequestRow>
      title={view === 'queue' ? '付款待办' : '申请记录'}
      description={filters.method && view === 'queue' ? '已选付款方式 · ' + filters.method.split(',').join('、') : view === 'mine' ? '仅显示本人发起的申请' : view === 'queue' ? '待审核和待付款的申请由财务共同处理' : '显示所有人的付款申请'}
      actions={<ExcelActions filters={filters} project={projects.find(p => p.id === filters.projectId)?.name} saved={retry} disabled={!data} />}
      label="付款申请列表" className={styles.requestRows}
      loading={result.loading || ('data' in result && !data)}
      error={'error' in result && <Alert type="error" message={result.error} action={<Button onClick={retry}>重试</Button>} />}
      emptyText="暂无符合条件的付款申请"
      rows={data?.list} current={filters.pageNo} total={data?.total} pageSize={filters.pageSize}
      onPageChange={(pageNo, pageSize) => filter({ pageNo, pageSize })}
      columns={[
        ...paymentColumns<RequestRow>(row => row.project),
        { title: '申请时间', render: (_, row) => {
          const [date, time] = formatBeijingTime(row.resubmittedAt || row.createdAt).split(' ');
          return <div className={styles.stacked}>{date}{time && <small>{row.resubmittedAt ? '已补充' : '发起'} {time}</small>}</div>;
        } },
        { title: '申请状态', align: 'center', render: (_, row) =>
          <Tag className={styles[row.state]} bordered={false}>{states[row.state]}</Tag> },
        { title: '操作', className: styles.actions, align: 'right', render: (_, row) => buttons(row) },
      ]}
    />
    <Suspense fallback={null}>
      {creating && <NewPayment projects={projects} close={close} saved={saved} />}
      {target && <ExistingPayment {...target} projects={projects} close={close} saved={saved} />}
    </Suspense>
  </>;
}
