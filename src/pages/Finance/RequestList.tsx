import { PlusOutlined } from '@ant-design/icons';
import { useAccess, useModel } from '@umijs/max';
import { Alert, Button, Select, Space, Tag } from 'antd';
import { lazy, Suspense, useEffect, useState } from 'react';
import { requests, methods, states, type Filters, type RequestRow, type View } from '@/domains/finance/requests';
import { DEFAULT_PAGE_SIZE } from '@/shared/constants/pagination';
import { useReadQuery } from '@/shared/hooks/useReadQuery';
import type { DialogMode } from './PaymentDialog';
import PaymentSearch from './PaymentSearch';
import PaymentMethodFilter from './PaymentMethodFilter';
import PaymentResults from './PaymentResults';
import styles from './index.less';

const PaymentExcelDialog = lazy(() => import('./PaymentExcelDialog'));
const ExistingPayment = lazy(() => import('./PaymentDialog').then(module => ({ default:module.ExistingPayment })));
const NewPayment = lazy(() => import('./PaymentDialog').then(module => ({ default:module.NewPayment })));
type Target = { id: number; mode: Exclude<DialogMode,'create'> };

async function readPage(filters: Filters, signal?: AbortSignal) {
  return { filters, page: await requests.page(filters, signal) };
}

export default function RequestList({ view }: { view: View }) {
  const access = useAccess();
  const { initialState } = useModel('@@initialState');
  const [filters,setFilters] = useState<Filters>({ view,pageNo:1 });
  const [resetCount, setResetCount] = useState(0);
  const [excel,setExcel] = useState<'import'|'export'>();
  const [creating,setCreating] = useState(false);
  const [target,setTarget] = useState<Target>();
  const { result,retry } = useReadQuery(readPage,filters);
  const data = 'data' in result && result.data.filters === filters ? result.data.page : undefined;
  const [lastProjects,setLastProjects] = useState(data?.projects);
  useEffect(() => {
    if (data?.projects != null) setLastProjects(data.projects);
  }, [data?.projects]);
  const cachedProjects = data?.projects ?? lastProjects;
  const projects = cachedProjects ?? [];
  const includeProjects = cachedProjects == null;
  useEffect(() => {
    if (!data) return;
    const lastPage = Math.max(1, Math.ceil(data.total / DEFAULT_PAGE_SIZE));
    if (filters.pageNo > lastPage) setFilters({ ...filters, pageNo: lastPage, includeProjects });
  }, [data, filters, includeProjects]);
  function filter(values: Partial<Filters>) { setFilters(prev => ({ ...prev,pageNo:1,includeProjects,...values })); }
  function close() { setTarget(undefined); setCreating(false); }
  function saved() { close(); retry(); }
  const manager = initialState?.permissionInfo?.isSuperAdmin || initialState?.permissionInfo?.roles.includes('manager');
  function buttons(row: RequestRow) {
    const own = row.applicantId === initialState?.currentUser?.id;
    const choose = (mode: Target['mode'],label: string) => <Button size="small" type="link" onClick={() => setTarget({ id:row.id,mode })}>{label}</Button>;
    return <Space size={0}>{choose('detail','查看')}
      {access.canRequestPayment && (own || manager) && ['pending','approved'].includes(row.state) && choose('withdraw','撤回')}
      {access.canRequestPayment && own && ['withdrawn','returned'].includes(row.state) && choose('resubmit',row.state === 'returned' ? '补充资料' : '修改并重提')}
      {access.canReviewPayment && row.state === 'pending' && choose('review','审批')}
      {access.canReviewPayment && row.state === 'approved' && choose('pay','登记付款')}</Space>;
  }
  const fields = {
    search: <PaymentSearch key={'search' + resetCount} name="搜索付款申请" value={filters.keyword}
      placeholder={view === 'mine' ? '申请编号 / 达人' : '申请编号 / 达人 / 发起人'} apply={keyword => filter({ keyword })} />,
    project: <label key="project">项目<Select aria-label="项目" allowClear placeholder="全部项目" value={filters.projectId} onChange={projectId => filter({ projectId })}
        options={projects.map(p => ({ value:p.id,label:p.name }))} /></label>,
    state: <label key="state">申请状态<Select aria-label="申请状态" allowClear placeholder={view === 'queue' ? '全部待办' : '全部状态'} value={filters.state}
        options={Object.entries(states).filter(([k]) => view !== 'queue' || k === 'approved' || k === 'pending').map(([value,label]) => ({ value,label }))}
        onChange={state => filter({ state })} /></label>,
    method: view === 'queue' ? <div key="method" className={styles.filterField}><span>付款方式</span>
      <PaymentMethodFilter value={filters.method} apply={method => filter({ method })} /></div> : <label key="method">付款方式<Select aria-label="付款方式" allowClear placeholder="全部方式" value={filters.method}
        options={methods.map(value => ({ value }))} onChange={method => filter({ method })} /></label>,
  };
  return <>
    {access.canRequestPayment && <Button icon={<PlusOutlined />} className={styles.newRequest} type="primary" disabled={!data} onClick={() => setCreating(true)}>发起付款申请</Button>}
    <section className={`jumoon-card ${styles.filters}`} aria-label="查询条件">
      {view === 'mine' ? [fields.search, fields.project, fields.state, fields.method]
        : view === 'queue' ? [fields.method, fields.state, fields.project, fields.search]
        : [fields.project, fields.state, fields.method, fields.search]}
      <Button onClick={() => { setResetCount(n => n + 1); setFilters({ view,pageNo:1,includeProjects }); }}>重置</Button>
    </section>
    <PaymentResults<RequestRow>
      title={view === 'queue' ? '付款待办' : '申请记录'}
      description={filters.method && view === 'queue' ? '已选付款方式 · ' + filters.method.split(',').join('、') : view === 'mine' ? '仅显示本人发起的申请' : view === 'queue' ? '待审核和待付款的申请由财务共同处理' : '记录按角色数据范围展示'}
      actions={(access.canImportPayments || access.canExportPayments) && <Space wrap>
        {access.canImportPayments && <Button onClick={() => setExcel('import')}>导入付款明细表</Button>}
        {access.canExportPayments && <Button onClick={() => setExcel('export')}>导出付款明细表</Button>}
      </Space>}
      label="付款申请列表" className={styles.requestRows}
      loading={result.loading || ('data' in result && !data)}
      error={'error' in result && <Alert type="error" message={result.error} action={<Button onClick={retry}>重试</Button>} />}
      emptyText="暂无符合条件的付款申请"
      rows={data?.list} current={filters.pageNo} total={data?.total} onPageChange={pageNo => filter({ pageNo })}
      columns={[
        { title: '申请编号', dataIndex: 'applicationNo' }, { title: '项目名称', dataIndex: 'project' },
        { title: '达人', dataIndex: 'creatorName' }, { title: '发起人', dataIndex: 'applicant' },
        { title: '付款方式', dataIndex: 'method' }, { title: '付款金额', align: 'right', render: (_, row) => `${row.currency} ${row.amount}` },
        { title: '申请状态', render: (_, row) => <Tag className={styles[row.state]} bordered={false}>{states[row.state]}</Tag> },
        { title: '操作', align: 'right', render: (_, row) => buttons(row) },
      ]}
    />
    <Suspense fallback={null}>{excel && <PaymentExcelDialog mode={excel} filters={filters} project={projects.find(p => p.id === filters.projectId)?.name}
      close={() => setExcel(undefined)} saved={retry} />}
    {creating && <NewPayment projects={projects} close={close} saved={saved} />}
    {target && <ExistingPayment {...target} projects={projects} close={close} saved={saved} />}</Suspense>
  </>;
}
