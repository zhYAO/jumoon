import { t as label } from '@/shared/messages';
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
import styles from './directory.less';

type Filters = Pick<UserPageQuery, 'email' | 'nickname' | 'roleId' | 'status'>;
type DirectoryState =
  | { status: 'loading' }
  | { status: 'ready'; page: PageResult<SysUser> }
  | { status: 'failed'; reason: string; denied: boolean };

export default function EmployeeDirectory() {
  const [form] = Form.useForm<Filters>();
  const [resetTarget, setResetTarget] = useState<SysUser>();
  const [creating, setCreating] = useState(false);
  const { loading: saving, run } = useAsyncAction();
  const [query, setQuery] = useState<UserPageQuery>({ pageNo: 1, pageSize: DEFAULT_PAGE_SIZE });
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
                    { title: '操作', width: 104, render: (_, row) => row.passwordResetProtected ? '—' : (
                      <Permission accessKey="canUserUpdatePassword" fallback="—">
                        <Button type="link" onClick={() => setResetTarget(row)}>重置密码</Button>
                      </Permission>
                    ) },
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
