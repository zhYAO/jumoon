import { useDialogFocus } from '@/shared/hooks/useDialogFocus';
import { PlusOutlined } from '@ant-design/icons';
import { Alert, Button, ConfigProvider, Form, Input, Modal, Spin, Table, message } from 'antd';
import { useRef, useState } from 'react';
import { projectService, type Project } from '@/domains/projects/service';
import { DeleteConfirmation } from '@/shared/components/DeleteConfirmation';
import { ListPagination } from '@/shared/components/ListPagination';
import { PageLayout } from '@/shared/components/PageLayout';
import { Permission } from '@/shared/components/Permission';
import { useReadQuery } from '@/shared/hooks/useReadQuery';
import { DEFAULT_PAGE_SIZE } from '@/shared/constants/pagination';
import { listButtonConfig, listPageTheme } from '@/shared/theme';

function CreateProject({ close, saved }: { close: () => void; saved: () => void }) {
  useDialogFocus();
  const [name, setName] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [key] = useState(() => crypto.randomUUID());
  const submitting = useRef(false);
  async function submit() {
    if (submitting.current || !name.trim()) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      await projectService.create(name.trim(), key);
      saved();
    } catch (e) {
      setError(e instanceof Error ? e.message : '创建项目失败，请重试');
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }
  return <Modal open centered width={516} title="新建项目" className="jumoon-dialog" okText="创建项目" cancelText="取消"
    onCancel={close} onOk={submit} confirmLoading={busy} okButtonProps={{ disabled: !name.trim() }}
    closable={!busy} keyboard={!busy} maskClosable={!busy} cancelButtonProps={{ disabled: busy }}>
    <p className="jumoon-dialog-hint">输入项目名称，便于申请付款时关联项目。</p>
    <Form layout="vertical" onFinish={submit}><Form.Item required label="项目名称" htmlFor="project-name"
      help={name && !name.trim() ? '请输入项目名称' : undefined} validateStatus={name && !name.trim() ? 'error' : undefined}>
      <Input id="project-name" maxLength={160} value={name} disabled={busy} onChange={e => setName(e.target.value)} autoFocus />
    </Form.Item></Form>
    {error && <Alert showIcon type="error" message={error} />}
  </Modal>;
}

export default function ProjectDirectory() {
  const [draft,setDraft] = useState('');
  const [query,setQuery] = useState({ name: '', pageNo: 1, pageSize: DEFAULT_PAGE_SIZE });
  const [deleting, setDeleting] = useState<Project>();
  const [creating,setCreating] = useState(false);
  const { result,retry } = useReadQuery(projectService.page,query);
  const page = 'data' in result ? result.data : undefined;
  function search(name: string) { setQuery({ ...query,name: name.trim(),pageNo: 1 }); }
  function deleted() {
    setDeleting(undefined);
    if (page?.list.length === 1 && query.pageNo > 1) setQuery({ ...query, pageNo: query.pageNo - 1 });
    else retry();
  }
  return <ConfigProvider button={listButtonConfig} theme={listPageTheme}>
    <PageLayout className="jumoon-directory" title="项目管理" actions={
      <Permission accessKey="canProjectCreate">
        <Button type="primary" icon={<PlusOutlined />} onClick={() => setCreating(true)}>新建项目</Button>
      </Permission>
    }>
      <Form className="jumoon-directory-filters" onFinish={() => search(draft)}><Input aria-label="搜索项目名称" placeholder="搜索项目名称"
        style={{ maxWidth:392 }} allowClear maxLength={160} value={draft} onChange={e => setDraft(e.target.value)} />
        <div className="jumoon-directory-filter-actions"><Button type="primary" htmlType="submit">查询</Button><Button onClick={() => { setDraft(''); search(''); }}>重置</Button></div>
      </Form>
      <section className="jumoon-directory-results" aria-busy={result.loading}><h2>项目列表</h2>
        {result.loading && <div className="jumoon-directory-loading"><Spin /></div>}
        {'error' in result && <Alert type="error" message="项目加载失败" description={result.error} action={<Button onClick={retry}>重试</Button>} />}
        {page && <><div className="jumoon-table-scroll"><Table<Project> rowKey="id" dataSource={page.list} pagination={false}
          locale={{ emptyText:'暂无符合条件的项目' }} columns={[{ title:'项目名称',dataIndex:'name', width:'60%' }, { title:'项目编号', dataIndex:'code' },
            { title:'操作', width:100, align:'right', render: (_, row) => row.canDelete
              ? <Button danger type="link" onClick={() => setDeleting(row)}>删除</Button> : '—' }]} /></div>
          <ListPagination current={query.pageNo} total={page.total} pageSize={query.pageSize}
            onChange={pageNo => setQuery({ ...query,pageNo })} /></>}
      </section>
    </PageLayout>
    {deleting && <DeleteConfirmation subject="项目" remove={() => projectService.remove(deleting.id)}
      onCancel={() => setDeleting(undefined)} onDeleted={deleted}>
      <p><strong>{deleting.name} · {deleting.code}</strong></p>
      <p>删除后项目将从列表和付款选项中移除，操作日志保留。仍有关联付款单的项目无法删除。</p>
    </DeleteConfirmation>}
    {creating && <CreateProject close={() => setCreating(false)} saved={() => {
      setCreating(false); setDraft(''); search(''); message.success('项目创建成功');
    }} />}
  </ConfigProvider>;
}
