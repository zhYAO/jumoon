import { t as fm } from '@/shared/messages';
import { Button, Form, Input, Modal, Select } from 'antd';
import { useEffect } from 'react';
import { useRoleOptions } from '../../hooks/useRoleOptions';
import { STATUS } from '@/shared/constants/status';
import styles from './index.less';

type Props = {
  open: boolean;
  confirmLoading?: boolean;
  onCancel: () => void;
  onSubmit: (values: Record<string, any>) => Promise<void>;
};

export function UserFormModal({
  open,
  confirmLoading,
  onCancel,
  onSubmit,
}: Props) {
  const [form] = Form.useForm();
  const roles = useRoleOptions(open);

  useEffect(() => {
    if (!open) return;
    form.resetFields();
    form.setFieldsValue({ status: STATUS.ENABLE });
  }, [open, form]);

  return (
    <Modal
      title={fm('system.user.create')}
      className="jumoon-dialog"
      styles={{ mask: { backgroundColor: 'rgba(27, 33, 68, 0.36)' } }}
      centered
      width={710}
      okText={fm('system.user.saveAccount')}
      okButtonProps={{ disabled: roles.failed || roles.loading }}
      cancelButtonProps={{ disabled: confirmLoading }}
      closable={!confirmLoading}
      maskClosable={!confirmLoading}
      keyboard={!confirmLoading}
      open={open}
      confirmLoading={confirmLoading}
      onCancel={onCancel}
      onOk={async () => {
        try {
          await onSubmit(await form.validateFields());
        } catch {
          /* 校验失败由表单项提示；接口失败已 toast，避免未捕获红屏 */
        }
      }}
      destroyOnClose
    >
      <p className="jumoon-dialog-hint">{fm('system.user.createHint')}</p>
      <Form name="employeeForm" form={form} layout="vertical" className={styles.fields}>
        <Form.Item
          name="email"
          label={fm('auth.email')}
          rules={[{ required: true, type: 'email', message: fm('system.user.emailRequired') }]}
        >
          <Input
            autoComplete="off"
            maxLength={320}
            placeholder={fm('system.user.workEmailHint')}
          />
        </Form.Item>
        <Form.Item
          name="password"
          label={fm('system.user.initPassword')}
          rules={[{ required: true, min: 6, message: fm('system.user.passwordMinRule') }]}
        >
          <Input.Password
            maxLength={1024}
            autoComplete="new-password"
            visibilityToggle={false}
            placeholder={fm('auth.newPasswordPlaceholder')}
          />
        </Form.Item>
        <Form.Item
          name="nickname"
          label={fm('system.user.displayName')}
          rules={[
            { required: true, whitespace: true, message: fm('system.user.nicknameRequired') },
          ]}
        >
          <Input
            maxLength={128}
            placeholder={fm('system.user.nicknameHint')}
          />
        </Form.Item>
        <Form.Item
          name="roleIds"
          label={fm('system.user.roles')}
          rules={[{ required: true, type: 'array', min: 1, message: fm('system.user.roleRequired') }]}
          help={
            roles.failed ? (
              <span>
                {fm('system.user.rolesFailed')}{' '}
                <Button type="link" onClick={roles.retry}>
                  {fm('auth.retry')}
                </Button>
              </span>
            ) : undefined
          }
        >
          <Select
            mode="multiple"
            optionFilterProp="label"
            allowClear
            loading={roles.loading}
            options={roles.options}
            placeholder={fm('system.user.roleHint')}
          />
        </Form.Item>
        <Form.Item name="status" label={fm('common.status')} rules={[{ required: true }]}>
          <Select
            options={[
              {
                label: fm('system.user.enabled'),
                value: STATUS.ENABLE,
              },
              { label: fm('common.disabled'), value: STATUS.DISABLE },
            ]}
          />
        </Form.Item>
        <Form.Item name="remark" label={fm('common.remark')}>
          <Input maxLength={500} placeholder={fm('system.user.optional')} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
