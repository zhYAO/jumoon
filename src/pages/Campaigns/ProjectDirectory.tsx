import { DownOutlined, PlusOutlined, RightOutlined, SearchOutlined } from '@ant-design/icons';
import { useAccess } from '@umijs/max';
import { Alert, Button, Empty, Form, Input, Spin, Tooltip } from 'antd';
import { Fragment, useEffect, useState } from 'react';
import { projectService, type Project, type ProjectMember } from '@/domains/projects/service';
import { DeleteConfirmation } from '@/shared/components/DeleteConfirmation';
import { ListPagination } from '@/shared/components/ListPagination';
import { LocalPage } from '@/shared/components/ListPagination/LocalPage';
import { PageLayout } from '@/shared/components/PageLayout';
import { TableText } from '@/shared/components/TableText';
import { useReadQuery } from '@/shared/hooks/useReadQuery';
import { DEFAULT_PAGE_SIZE } from '@/shared/constants/pagination';
import { colors } from '@/shared/theme';
import { ProjectEditor } from './ProjectEditor';
import styles from './projects.less';

type Removal = { project: Project; member?: ProjectMember };

function OtherProjects({ names }: { names: string[] }) {
  if (!names.length) return <span className={styles.muted}>—</span>;
  return <TableText fullText={names.join('、')}>
    {names.length === 1 ? names[0] : `${names[0]} 等 ${names.length} 个`}
  </TableText>;
}

function DeleteProjectButton({ project, onDelete }: { project: Project; onDelete: () => void }) {
  const [open, setOpen] = useState(false);
  if (project.canDelete) return <Button danger type="link" onClick={onDelete}>删除</Button>;

  const { creators, paymentCount } = project;
  const links = [
    creators.length > 0 && `${creators.length} 名达人`,
    paymentCount > 0 && `${paymentCount} 笔付款单`,
  ].filter(Boolean).join('和 ');
  const reason = links ? `该项目仍关联 ${links}，暂时无法删除。` : '该项目仍有关联付款单，暂时无法删除。';
  return <Tooltip title={reason} trigger={['hover', 'focus']} placement="topRight" open={open} onOpenChange={setOpen}
    color={colors.text} classNames={{ root: styles.deleteTip }}>
    <span tabIndex={0} className={styles.disabledDelete} onKeyDown={e => { if (e.key === 'Escape') setOpen(false); }}>
      <Button type="link" disabled aria-description={reason}>删除</Button>
    </span>
  </Tooltip>;
}

export default function ProjectDirectory() {
  const { canProjectCreate } = useAccess();
  const [draft, setDraft] = useState('');
  const [query, setQuery] = useState({ name: '', pageNo: 1, pageSize: DEFAULT_PAGE_SIZE });
  const [removal, setRemoval] = useState<Removal>();
  const [editing, setEditing] = useState<Project | 'create'>();
  const [expanded, setExpanded] = useState<number>();
  const { result, retry } = useReadQuery(projectService.page, query);
  const page = 'data' in result ? result.data : undefined;

  useEffect(() => {
    if (page && query.pageNo > 1 && !page.list.length) {
      setQuery({ ...query, pageNo: Math.max(1, Math.ceil(page.total / query.pageSize)) });
    }
  }, [page, query]);

  function search(name: string) {
    setExpanded(undefined);
    setQuery({ ...query, name: name.trim(), pageNo: 1 });
  }

  function saved(id: number, hasCreators: boolean) {
    if (editing === 'create') {
      setDraft('');
      setQuery({ ...query, name: '', pageNo: 1 });
    } else retry();
    setEditing(undefined);
    setExpanded(hasCreators ? id : undefined);
  }

  function removed() {
    if (!removal?.member || removal.project.creators.length === 1) setExpanded(undefined);
    setRemoval(undefined);
    retry();
  }

  return <>
    <PageLayout className="jumoon-directory" title="项目管理" actions={canProjectCreate &&
      <Button type="primary" icon={<PlusOutlined />} onClick={() => setEditing('create')}>新建项目</Button>}>
      <Form className="jumoon-directory-filters" onFinish={() => search(draft)}>
        <Input aria-label="搜索项目名称或达人名称" placeholder="搜索项目名称或达人名称" suffix={<SearchOutlined />}
          className={styles.search} allowClear maxLength={160} value={draft} onChange={e => setDraft(e.target.value)} />
        <div className="jumoon-directory-filter-actions">
          <Button type="primary" htmlType="submit">查询</Button>
          <Button onClick={() => { setDraft(''); search(''); }}>重置</Button>
        </div>
      </Form>
      <section className="jumoon-directory-results" aria-busy={result.loading}>
        <h2>项目列表</h2>
        {result.loading && <div className="jumoon-directory-loading"><Spin /></div>}
        {'error' in result && <Alert type="error" message="项目加载失败" description={result.error}
          action={<Button onClick={retry}>重试</Button>} />}
        {page && <>
          <div className={`jumoon-table-scroll ${styles.scroll}`} role="region" aria-label="项目列表" tabIndex={0}>
            <table className={styles.projects} aria-label="项目">
              <colgroup><col /><col /><col /></colgroup>
              <thead><tr><th>项目名称</th><th>达人数</th><th>操作</th></tr></thead>
              <tbody>{page.list.map(project => {
                const { id, name, creators } = project;
                const open = expanded === id && creators.length > 0;
                const toggle = () => setExpanded(open ? undefined : id);
                return <Fragment key={id}>
                  <tr className={open ? styles.open : undefined}>
                    <th scope="row">
                      <TableText renderButton={creators.length ? text =>
                        <button type="button" aria-expanded={open} onClick={toggle}>
                          {open ? <DownOutlined aria-hidden /> : <RightOutlined aria-hidden />}
                          {text}
                        </button> : undefined}>{name}</TableText>
                    </th>
                    <td>{creators.length
                      ? <button type="button" aria-expanded={open} aria-label={'查看 ' + name + ' 的达人'} onClick={toggle}>
                        {creators.length} 人</button> : <span className={styles.muted}>0 人</span>}</td>
                    <td className={styles.actions}>
                      {canProjectCreate && <>
                        <Button type="link" onClick={() => setEditing(project)}>添加达人</Button>
                        <span className={styles.divider} aria-hidden="true" />
                      </>}
                      <DeleteProjectButton project={project} onDelete={() => setRemoval({ project })} />
                    </td>
                  </tr>
                  {open && <tr><td colSpan={3} className={styles.expansion}>
                    <LocalPage rows={creators} label={name + ' 的达人列表'} className={styles.members}>
                      {members => <table aria-label={name + ' 的达人'}>
                        <thead><tr><th>达人名称</th><th>同时参与的其他项目</th><th>操作</th></tr></thead>
                        <tbody>{members.map(member =>
                          <tr key={member.membershipId}>
                            <th scope="row"><TableText>{member.name}</TableText></th>
                            <td><OtherProjects names={member.otherProjects} /></td>
                            <td className={styles.actions}>{canProjectCreate
                              ? <Button type="link" onClick={() => setRemoval({ project, member })}>移出项目</Button> : '—'}</td>
                          </tr>)}</tbody>
                      </table>}
                    </LocalPage>
                  </td></tr>}
                </Fragment>;
              })}</tbody>
            </table>
            {!page.list.length && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="暂无符合条件的项目" />}
          </div>
          <ListPagination current={query.pageNo} total={page.total} pageSize={query.pageSize} unit="个项目"
            onChange={(pageNo, pageSize) => { setExpanded(undefined); setQuery({ ...query, pageNo, pageSize }); }} />
        </>}
      </section>
    </PageLayout>
    {editing && <ProjectEditor project={editing === 'create' ? undefined : editing} close={() => setEditing(undefined)} saved={saved} />}
    {removal && (removal.member
      ? <DeleteConfirmation subject="达人" action="移出" title={`将 ${removal.member.name} 移出项目？`}
          remove={() => projectService.removeCreator(removal.project.id, removal.member!.membershipId)}
          onCancel={() => setRemoval(undefined)} onDeleted={removed}>
          <p><strong>{removal.project.name}</strong></p>
          <p>只解除与本项目的关联，其他项目和历史付款记录不受影响。</p>
        </DeleteConfirmation>
      : <DeleteConfirmation subject="项目" remove={() => projectService.remove(removal.project.id)}
          onCancel={() => setRemoval(undefined)} onDeleted={removed}>
          <p><strong>{removal.project.name} · {removal.project.code}</strong></p>
          <p>删除后项目将从列表和付款选项中移除，操作日志保留。仍有关联付款单的项目无法删除。</p>
        </DeleteConfirmation>)}
  </>;
}
