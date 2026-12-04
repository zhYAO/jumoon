import { useDialogFocus } from '@/shared/hooks/useDialogFocus';
import { t as label } from '@/shared/messages';
import { useAccess, useModel } from '@umijs/max';
import { EmployeeEditModal } from '@/domains/iam/components/EmployeeEditModal';
import { ResetPasswordModal } from '@/domains/iam/components/ResetPasswordModal';
import { PlusOutlined } from '@ant-design/icons';
import { Permission } from '@/shared/components/Permission';
import { UserFormModal } from '@/domains/iam/components/UserFormModal';
import { useAsyncAction } from '@/shared/hooks/useAsyncAction';
import {
  Alert,
  Button,
  ConfigProvider,
  Form,
  Input,
  Modal,
  Pagination,
  Select,
  Spin,
  Table,
  Tag,
} from 'antd';
import dayjs from 'dayjs';
import { useEffect, useRef, useState } from 'react';
import { roleService } from '@/domains/iam/services/roleService';
import { userService, type UserPageQuery } from '@/domains/iam/services/userService';
import type { SysUser } from '@/domains/iam/types';
import type { PageResult } from '@/shared/api/types';
import { DEFAULT_PAGE_SIZE } from '@/shared/constants/pagination';
import { isApiError } from '@/shared/api/client';
import modal from '@/domains/iam/components/UserFormModal/index.less';
import styles from './directory.less';

type Filters = Pick<UserPageQuery, 'email' | 'nickname' | 'roleId' | 'status'>;
type DirectoryState =
  | { status: 'loading' }
  | { status: 'ready'; page: PageResult<SysUser> }
  | { status: 'failed'; reason: string; denied: boolean };

export default function EmployeeDirectory() {
  const [form] = Form.useForm<Filters>();
  const access = useAccess();
  const { setInitialState } = useModel('@@initialState');
  const [deleteTarget, setDeleteTarget] = useState<SysUser>();
  const [editTarget, setEditTarget] = useState<SysUser>();
  const [resetTarget, setResetTarget] = useState<SysUser>();
  const [creating, setCreating] = useState(false);
  useDialogFocus(Boolean(creating || deleteTarget || editTarget || resetTarget));
  const { loading: saving, run } = useAsyncAction();
  const [query, setQuery] = useState<UserPageQuery & { pageNo: number; pageSize: number }>({ pageNo: 1, pageSize: DEFAULT_PAGE_SIZE });
  const [state, setState] = useState<DirectoryState>({ status: 'loading' });
  const [roles, setRoles] = useState<{ label: string; value: number }[]>([]);
  const rolesLoaded = useRef(false);

  useEffect(() => {
    // Discard a late response when filters change or the employee leaves the page.
    let active = true;
    setState({ status: 'loading' });
    Promise.all([
      userService.page(query, true),
      rolesLoaded.current ? undefined : roleService.listAllSimple(true),
    ])
      .then(([page, options]) => {
        if (!active) return;
        if (options) {
          setRoles(options.map(({ id, name }) => ({ label: name, value: id })));
          rolesLoaded.current = true;
        }
        const lastPage = Math.max(1, Math.ceil(page.total / query.pageSize));
        if (query.pageNo > lastPage) {
          setQuery({ ...query, pageNo: lastPage });
          return;
        }
        setState({ status: 'ready', page });
      })
      .catch((error: unknown) => {
        if (active)
          setState({
            status: 'failed',
            reason: error instanceof Error ? error.message : '',
            denied: isApiError(error) && error.code === 403,
          });
      });
    return () => {
      active = false;
    };
  }, [query]);

  const search = (values: Filters) => setQuery({ ...values, pageNo: 1, pageSize: query.pageSize });
  const page = state.status === 'ready' ? state.page : undefined;
  const title = label('system.user.title');
  const enabled = label('system.user.enabled');
  const disabled = label('common.disabled');
  return (
    <ConfigProvider
      button={{ autoInsertSpace: false }}
      theme={{
        components: { Pagination: { itemSize: 32 }, Button: { primaryShadow: 'none' } },
        token: {
          colorPrimary: '#1b2144',
          colorBorder: '#dde2eb',
          colorText: '#253047',
          controlHeight: 44,
          borderRadius: 6,
          fontFamily: 'inherit',
        },
      }}
    >
      <section className={styles.directory}>
        <header>
          <Permission accessKey="canUserCreate">
            <Button
              className={styles.add}
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => setCreating(true)}
            >
              {label('system.user.addUser')}
            </Button>
          </Permission>
          <h1>{title}</h1>
          <p>{label('system.user.subtitle')}</p>
        </header>
        <Form form={form} className={styles.filters} onFinish={search}>
          <Form.Item name="email">
            <Input
              allowClear
              aria-label={label('system.user.email')}
              placeholder={label('system.user.email')}
            />
          </Form.Item>
          <Form.Item name="nickname">
            <Input
              allowClear
              aria-label={label('system.user.nickname')}
              placeholder={label('system.user.nickname')}
            />
          </Form.Item>
          <Form.Item name="roleId">
            <Select
              allowClear
              aria-label={label('system.user.roles')}
              placeholder={label('system.user.roles')}
              options={roles}
            />
          </Form.Item>
          <Form.Item name="status">
            <Select
              allowClear
              aria-label={label('common.status')}
              placeholder={label('common.status')}
              options={[
                { value: 0, label: enabled },
                { value: 1, label: disabled },
              ]}
            />
          </Form.Item>
          <div className={styles.buttons}>
            <Button htmlType="submit" type="primary">
              {label('system.user.search')}
            </Button>
            <Button
              onClick={() => {
                form.resetFields();
                search({});
              }}
            >
              {label('system.user.reset')}
            </Button>
          </div>
        </Form>
        <section
          className={styles.results}
          aria-label={title}
          aria-busy={state.status === 'loading'}
        >
          <h2>{title}</h2>
          {state.status === 'failed' ? (
            <Alert
              type="error"
              showIcon
              message={label(state.denied ? 'auth.unavailable' : 'system.user.loadFailed')}
              description={state.reason}
              action={<Button onClick={() => setQuery({ ...query })}>{label('auth.retry')}</Button>}
            />
          ) : state.status === 'loading' ? (
            <div className={styles.loading}>
              <Spin />
            </div>
          ) : (
            <>
              <div className={styles.rows}>
                <Table<SysUser>
                  rowKey="id"
                  pagination={false}
                  tableLayout="fixed"
                  dataSource={page?.list}
                  locale={{ emptyText: label('system.user.noResults') }}
                  columns={[
                    { title: 'ID', dataIndex: 'id', width: 72 },
                    {
                      title: label('system.user.identity'),
                      dataIndex: 'email',
                      render: (email, row) => (
                        <div className={styles.identity}>
                          <strong>{email}</strong>
                          <small>{row.nickname}</small>
                        </div>
                      ),
                    },
                    {
                      title: label('system.user.roles'),
                      dataIndex: 'roleNames',
                      width: '19%',
                      render: (names: string[]) => names?.join('、') || '—',
                    },
                    {
                      title: label('common.status'),
                      dataIndex: 'status',
                      width: 94,
                      render: (status) => (
                        <Tag
                          bordered={false}
                          className={status === 0 ? styles.enabled : styles.disabled}
                        >
                          {status === 0 ? enabled : disabled}
                        </Tag>
                      ),
                    },
                    {
                      title: label('common.createdAt'),
                      dataIndex: 'createdAt',
                      width: '22%',
                      render: (value) => (value ? dayjs(value).format('YYYY-MM-DD HH:mm') : '—'),
                    },
                    { title: '操作', width: 196, render: (_, row) => {
                      const edit = access.canUserUpdate && row.canEditProfile === true;
                      const reset = access.canUserUpdatePassword && !row.passwordResetProtected;
                      const remove = access.canUserDelete && row.managementProtected === false;
                      if (!edit && !reset && !remove) return '—';
                      return <span className={styles.actions}>
                        {edit && <Button type="link" onClick={() => setEditTarget(row)}>编辑</Button>}
                        {reset && <Button type="link" onClick={() => setResetTarget(row)}>重置密码</Button>}
                        {remove && <Button type="link" danger onClick={() => setDeleteTarget(row)}>删除</Button>}
                      </span>;
                    } },
                  ]}
                />
              </div>
              <footer>
                <span>
                  {label('system.user.count', { total: page?.total ?? 0 })}
                </span>
                <Pagination
                  current={query.pageNo}
                  pageSize={query.pageSize}
                  total={page?.total}
                  showSizeChanger={(page?.total ?? 0) > DEFAULT_PAGE_SIZE}
                  pageSizeOptions={[20, 50, 100]}
                  onChange={(current, size) =>
                    setQuery({
                      ...query,
                      pageNo: size === query.pageSize ? current : 1,
                      pageSize: size,
                    })
                  }
                />
              </footer>
            </>
          )}
        </section>
      </section>
      {deleteTarget && <Modal open centered width={584} className={modal.create} styles={{ mask:{ background:'rgba(27,33,68,.4)' } }} title="确认删除用户？" closable={false}
        okText="确认删除" cancelText="取消" okButtonProps={{ danger:true,style:{ background:'#a13d4d', borderColor:'#1b2144', minWidth:116 } }} confirmLoading={saving} cancelButtonProps={{ disabled:saving }}
        onCancel={() => { if (!saving) setDeleteTarget(undefined); }} onOk={async () => {
          if (saving || !await run(() => userService.remove(deleteTarget.id), '用户已删除')) return;
          setDeleteTarget(undefined);
          setQuery(current => ({ ...current }));
        }}>
        <p><strong>{deleteTarget.nickname} · {deleteTarget.email}</strong></p>
        <p>删除后，此员工将无法再登录 JUMOON，所有会话立即失效。已有项目和付款记录保留原归属。</p>
      </Modal>}
      {editTarget && <EmployeeEditModal user={editTarget} onCancel={() => setEditTarget(undefined)}
        onSaved={nickname => {
          if (nickname) {
            void setInitialState(current => {
              if (!current?.permissionInfo || current.currentUser?.id !== editTarget.id) return current;
              const user = { ...current.currentUser, nickname };
              return { ...current, name: nickname, currentUser: user, permissionInfo: { ...current.permissionInfo, user } };
            });
          }
          setEditTarget(undefined);
          setQuery(current => ({ ...current }));
        }} />}
      {resetTarget && <ResetPasswordModal user={resetTarget} onClose={() => setResetTarget(undefined)} />}
      <UserFormModal
        open={creating}
        confirmLoading={saving}
        onCancel={() => setCreating(false)}
        onSubmit={async (values) => {
          if (!(await run(() => userService.create(values), label('system.user.created')))) return;
          setCreating(false);
          // Show the saved account even if the previous filters excluded it.
          const email = values.email.trim().toLowerCase();
          form.resetFields();
          form.setFieldsValue({ email });
          search({ email });
        }}
      />
    </ConfigProvider>
  );
}
