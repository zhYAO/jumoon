import { useDialogFocus } from '@/shared/hooks/useDialogFocus';
import { PlusOutlined } from '@ant-design/icons';
import { Alert, Button, ConfigProvider, Form, Input, Modal, Pagination, Spin, Table, message } from 'antd';
import { useRef, useState } from 'react';
import { projectService, type Project } from '@/domains/projects/service';
import { Permission } from '@/shared/components/Permission';
import { useReadQuery } from '@/shared/hooks/useReadQuery';
import { DEFAULT_PAGE_SIZE } from '@/shared/constants/pagination';
import modal from '@/domains/iam/components/UserFormModal/index.less';
import styles from '../system/User/directory.less';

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
  return <Modal open centered width={516} title="新建项目" className={modal.create} okText="创建项目" cancelText="取消"
    onCancel={close} onOk={submit} confirmLoading={busy} okButtonProps={{ disabled: !name.trim() }}
    closable={!busy} keyboard={!busy} maskClosable={!busy} cancelButtonProps={{ disabled: busy }}>
    <p className={modal.hint}>输入项目名称，便于申请付款时关联项目。</p>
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
  const [creating,setCreating] = useState(false);
  const { result,retry } = useReadQuery(projectService.page,query);
  const page = 'data' in result ? result.data : undefined;
  function search(name: string) { setQuery({ ...query,name: name.trim(),pageNo: 1 }); }
  return <ConfigProvider button={{ autoInsertSpace:false }} theme={{ token: { colorPrimary:'#1b2144', colorBorder:'#dde2eb', controlHeight:44, borderRadius:6, fontFamily:'inherit' } }}>
    <section className={styles.directory}>
      <header><Permission accessKey="canProjectCreate"><Button type="primary" className={styles.add} icon={<PlusOutlined />} onClick={() => setCreating(true)}>新建项目</Button></Permission>
        <h1>项目管理</h1><p>维护付款管理与财务看板使用的项目名册。</p></header>
      <Form className={styles.filters} onFinish={() => search(draft)}><Input aria-label="搜索项目名称" placeholder="搜索项目名称"
        style={{ maxWidth:392 }} allowClear maxLength={160} value={draft} onChange={e => setDraft(e.target.value)} />
        <div className={styles.buttons}><Button type="primary" htmlType="submit">查询</Button><Button onClick={() => { setDraft(''); search(''); }}>重置</Button></div>
      </Form>
      <section className={styles.results} aria-busy={result.loading}><h2>项目列表</h2>
        {result.loading && <div className={styles.loading}><Spin /></div>}
        {'error' in result && <Alert type="error" message="项目加载失败" description={result.error} action={<Button onClick={retry}>重试</Button>} />}
        {page && <><div className={styles.rows}><Table<Project> rowKey="id" dataSource={page.list} pagination={false}
          locale={{ emptyText:'暂无符合条件的项目' }} columns={[{ title:'项目名称',dataIndex:'name', width:'69%' }, { title:'项目编号', dataIndex:'code' }]} /></div>
          <footer><span>共 {page.total} 条</span><Pagination current={query.pageNo} total={page.total} pageSize={query.pageSize}
            showSizeChanger={false} onChange={pageNo => setQuery({ ...query,pageNo })} /></footer></>}
      </section>
    </section>
    {creating && <CreateProject close={() => setCreating(false)} saved={() => {
      setCreating(false); setDraft(''); search(''); message.success('项目创建成功');
    }} />}
  </ConfigProvider>;
}
