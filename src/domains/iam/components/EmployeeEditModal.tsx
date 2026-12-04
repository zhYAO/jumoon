import { Alert, Button, Form, Input, Modal, Select } from 'antd';
import { useState } from 'react';
import { STATUS } from '@/shared/constants/status';
import { useAsyncAction } from '@/shared/hooks/useAsyncAction';
import { useRoleOptions } from '../hooks/useRoleOptions';
import { userService, type EmployeeChanges } from '../services/userService';
import type { SysUser } from '../types';
import styles from './UserFormModal/index.less';

export function EmployeeEditModal({ user, onCancel, onSaved }: {
  user: SysUser; onCancel: () => void; onSaved: (nickname?: string) => void;
}) {
  const [nickname, setNickname] = useState(user.nickname);
  const [remark, setRemark] = useState(user.remark ?? '');
  const [status, setStatus] = useState(user.status);
  const originalRoles = user.roleIds ?? [];
  const [roleIds, setRoleIds] = useState(originalRoles);
  const mayAssign = user.managementProtected === false && originalRoles.length > 0;
  const roles = useRoleOptions(mayAssign, 'edit');
  const rolesChanged = roleIds.length !== originalRoles.length || roleIds.some(id => !originalRoles.includes(id));
  const [failed, setFailed] = useState(false);
  const { loading, run } = useAsyncAction();
  const name = nickname.trim();
  const profileChanged = name !== user.nickname || remark !== (user.remark ?? '');
  const statusChanged = status !== user.status;
  const disabling = status === STATUS.DISABLE;

  const canSave = Boolean(name) && (profileChanged || statusChanged || rolesChanged)
    && (!rolesChanged || (roleIds.length > 0 && roleIds.every(id => roles.options.some(option => option.value === id))));

  // Send only edited fields so saving a note cannot replay an old status.
  async function save() {
    if (!canSave) return;
    const changes: EmployeeChanges = {};
    if (rolesChanged) {
      changes.roleIds = roleIds;
      changes.originalRoleIds = originalRoles;
    }
    if (name !== user.nickname) changes.nickname = name;
    if (remark !== (user.remark ?? '')) changes.remark = remark || null;
    if (statusChanged) changes.status = status;
    setFailed(false);
    const saved = await run(
      () => profileChanged || rolesChanged ? userService.update(user.id, changes) : userService.updateStatus(user.id, status),
      rolesChanged ? '员工角色已保存' : profileChanged ? '员工资料已保存' : disabling ? '员工已停用' : '员工已启用',
    );
    if (saved) onSaved(changes.nickname);
    else setFailed(true);
  }

  return <Modal open centered title="编辑用户" width={710} className="jumoon-dialog"
    styles={{ mask: { backgroundColor: 'rgba(27, 33, 68, 0.36)' } }}
    okText="保存" cancelText="取消" okButtonProps={{ disabled: !canSave }}
    confirmLoading={loading} closable={!loading} maskClosable={!loading} keyboard={!loading}
    cancelButtonProps={{ disabled: loading }} onCancel={onCancel} onOk={save}>
    <p className="jumoon-dialog-hint">账号用于员工登录，角色决定其菜单和操作权限。</p>
    <Form layout="vertical" className={styles.fields}>
      <Form.Item style={{ gridColumn: '1 / -1' }} label="工作邮箱" htmlFor="edit-email">
        <Input id="edit-email" value={user.email} readOnly />
      </Form.Item>
      <Form.Item label="用户昵称" htmlFor="edit-nickname" required
        validateStatus={name ? undefined : 'error'} help={name ? undefined : '请输入用户昵称'}>
        <Input id="edit-nickname" maxLength={128} disabled={loading} value={nickname}
          onChange={e => { setFailed(false); setNickname(e.target.value); }} />
      </Form.Item>
      <Form.Item label="角色" htmlFor="edit-roles" required
        validateStatus={roleIds.length ? undefined : 'error'} help={roleIds.length ? undefined : '请至少选择一个角色'}>
        <Select id="edit-roles" mode="multiple" value={roleIds} options={roles.options} optionFilterProp="label"
          labelRender={({ label, value }) => label ?? user.roleNames?.[originalRoles.indexOf(Number(value))] ?? value}
          loading={roles.loading} disabled={!mayAssign || loading || roles.loading || roles.failed}
          placeholder="选择一个或多个角色" onChange={ids => { setFailed(false); setRoleIds(ids); }} />
        {roles.failed && <Alert type="error" message="角色加载失败" action={<Button type="link" onClick={roles.retry}>重试</Button>} />}
      </Form.Item>
      <Form.Item label="状态" htmlFor="edit-status" required>
        <Select id="edit-status" value={status} disabled={loading || user.managementProtected !== false}
          onChange={value => { setFailed(false); setStatus(value); }}
          options={[{ value: STATUS.ENABLE, label: '启用' }, { value: STATUS.DISABLE, label: '停用' }]} />
      </Form.Item>
      <Form.Item label="备注" htmlFor="edit-remark">
        <Input id="edit-remark" maxLength={500} placeholder="选填" disabled={loading} value={remark}
          onChange={e => { setFailed(false); setRemark(e.target.value); }} />
      </Form.Item>
    </Form>
    {failed && <Alert type="error" showIcon message="保存未成功，请重试；若仍失败，请刷新列表核对账号状态与权限。" />}
    {statusChanged && <Alert style={{ marginTop: 12 }} type={disabling ? 'warning' : 'info'} showIcon
      message={disabling ? '保存后，该员工的所有会话将失效，账号将无法登录。' : '保存后，该员工可使用原有密码重新登录。停用前的会话仍然失效。'} />}
  </Modal>;
}
