import { useDialogFocus } from '@/shared/hooks/useDialogFocus';
import { Alert, Button, ConfigProvider, Descriptions, Form, Input, Modal, Pagination, Select, Spin, Table, Tag } from 'antd';
import { useState } from 'react';
import { roleService, type RolePageQuery } from '@/domains/iam/services/roleService';
import { DATA_SCOPE, DATA_SCOPE_VALUE_ENUM, ROLE_TYPE_VALUE_ENUM, type SysRole } from '@/domains/iam/types';
import { DEFAULT_PAGE_SIZE } from '@/shared/constants/pagination';
import { useReadQuery } from '@/shared/hooks/useReadQuery';
import modal from '@/domains/iam/components/UserFormModal/index.less';
import styles from '../User/directory.less';

type Filters = Pick<RolePageQuery, 'name' | 'code' | 'status' | 'type'>;
const scopeLabel = (value: number) => DATA_SCOPE_VALUE_ENUM[value as keyof typeof DATA_SCOPE_VALUE_ENUM]?.text;
const typeLabel = (value: number) => ROLE_TYPE_VALUE_ENUM[value as keyof typeof ROLE_TYPE_VALUE_ENUM]?.text;
const typeOptions = Object.entries(ROLE_TYPE_VALUE_ENUM).map(([value, item]) => ({ value: Number(value), label: item.text }));

function roleStatus(value: number) {
  return <Tag bordered={false} className={value === 0 ? styles.enabled : styles.disabled}>{value === 0 ? '启用' : '停用'}</Tag>;
}

function RoleDetailModal({ id, onClose }: { id: number; onClose: () => void }) {
  useDialogFocus();
  const { result, retry } = useReadQuery(roleService.get, id);
  const role = 'data' in result ? result.data : undefined;
  return <Modal open centered width={710} title="角色详情" className={modal.create} onCancel={onClose}
    styles={{ mask: { backgroundColor: 'rgba(27, 33, 68, 0.36)' } }}
    footer={<Button type="primary" onClick={onClose}>关闭</Button>}>
    {result.loading && <Spin />}
    {'error' in result && <Alert type="error" message={result.error} action={<Button onClick={retry}>重试</Button>} />}
    {role && <Descriptions bordered size="small" column={1} style={{ marginTop: 16 }}>
      <Descriptions.Item label="角色名称">{role.name}（{role.code}）</Descriptions.Item>
      <Descriptions.Item label="状态">{roleStatus(role.status)}</Descriptions.Item>
      <Descriptions.Item label="数据范围">{scopeLabel(role.dataScope)}</Descriptions.Item>
      {role.dataScope === DATA_SCOPE.CUSTOM && <Descriptions.Item label="指定部门">{role.departments.join('、') || '未指定部门'}</Descriptions.Item>}
      {role.paymentScope !== null && <Descriptions.Item label="付款管理范围">
        {role.paymentScope === DATA_SCOPE.SELF ? '仅本人经办' : scopeLabel(role.paymentScope)}
      </Descriptions.Item>}
      <Descriptions.Item label="菜单与操作权限">
        {role.grants.length ? role.grants.map(grant => <div key={grant.permission}>{grant.name} · {grant.permission}</div>)
          : role.status === 1 ? '角色已停用，权限未生效' : '暂无生效权限'}
      </Descriptions.Item>
    </Descriptions>}
  </Modal>;
}

export default function SystemRolePage() {
  const [form] = Form.useForm<Filters>();
  const [query, setQuery] = useState<Filters & { pageNo: number; pageSize: number }>({ pageNo: 1, pageSize: DEFAULT_PAGE_SIZE });
  const [selected, setSelected] = useState<number>();
  const { result, retry } = useReadQuery(roleService.page, query);
  const page = 'data' in result ? result.data : undefined;
  const search = (values: Filters) => setQuery({ ...values, pageNo: 1, pageSize: query.pageSize });
  return <ConfigProvider button={{ autoInsertSpace: false }} theme={{ token: {
    colorPrimary: '#1b2144', colorLink: '#665282', colorBorder: '#dde2eb', colorText: '#253047', controlHeight: 44, borderRadius: 6, fontFamily: 'inherit',
  } }}>
    <section className={styles.directory}>
      <header><h1>角色管理</h1><p>查看角色、菜单权限和数据范围</p></header>
      <Form form={form} className={styles.filters} onFinish={search}>
        <Form.Item name="name"><Input allowClear aria-label="角色名称" placeholder="角色名称" /></Form.Item>
        <Form.Item name="code"><Input allowClear aria-label="角色编码" placeholder="角色编码" /></Form.Item>
        <Form.Item name="type"><Select allowClear aria-label="类型" placeholder="类型" options={typeOptions} /></Form.Item>
        <Form.Item name="status"><Select allowClear aria-label="状态" placeholder="状态" options={[
          { value: 0, label: '启用' }, { value: 1, label: '停用' }]} /></Form.Item>
        <div className={styles.buttons}><Button type="primary" htmlType="submit">查询</Button>
          <Button onClick={() => { form.resetFields(); search({}); }}>重置</Button></div>
      </Form>
      <section className={styles.results} aria-busy={result.loading}>
        <h2>角色管理</h2>
        {result.loading && <div className={styles.loading}><Spin /></div>}
        {'error' in result && <Alert type="error" message="角色加载失败" description={result.error} action={<Button onClick={retry}>重试</Button>} />}
        {page && <><div className={styles.rows}><Table<SysRole> rowKey="id" dataSource={page.list} pagination={false}
          locale={{ emptyText: '暂无符合条件的角色' }} columns={[
            { title: '名称', dataIndex: 'name' }, { title: '编码', dataIndex: 'code' },
            { title: '类型', dataIndex: 'type', render: typeLabel }, { title: '数据范围', dataIndex: 'dataScope', render: scopeLabel },
            { title: '排序', dataIndex: 'sort', width: 72 }, { title: '状态', dataIndex: 'status', render: roleStatus },
            { title: '备注', dataIndex: 'remark', ellipsis: true, render: value => value || '—' },
            { title: '操作', width: 86, render: (_, row) => <Button type="link" onClick={() => setSelected(row.id)}>查看</Button> },
          ]} /></div>
          <footer><span>共 {page.total} 条</span><Pagination current={query.pageNo} total={page.total} pageSize={query.pageSize}
            showSizeChanger={false} onChange={pageNo => setQuery({ ...query, pageNo })} /></footer></>}
      </section>
    </section>
    {selected !== undefined && <RoleDetailModal id={selected} onClose={() => setSelected(undefined)} />}
  </ConfigProvider>;
}
