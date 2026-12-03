import { Alert, Form, Input, Modal } from 'antd';
import { useAsyncAction } from '@/shared/hooks/useAsyncAction';
import type { SysUser } from '../types';
import { userService } from '../services/userService';

export function ResetPasswordModal({ user, onClose }: { user: SysUser; onClose: () => void }) {
  const [form] = Form.useForm<{ password: string }>();
  const { loading, run } = useAsyncAction();
  return <Modal open centered title="重置密码" width={624} onCancel={onClose} cancelText="取消"
    closable={!loading} maskClosable={!loading} keyboard={!loading} cancelButtonProps={{ disabled: loading }}
    okText="确认重置" okButtonProps={{ danger: true }} confirmLoading={loading} onOk={() => form.submit()}>
    <p>员工账号 {user.email}</p>
    <Alert type="warning" message="重置后，目标用户的旧会话将失效。" />
    <Form form={form} layout="vertical" style={{ marginTop: 16 }} onFinish={async ({ password }) => {
      if (await run(() => userService.updatePassword(user.id, password), '密码已重置')) onClose();
    }}>
      <Form.Item name="password" label="新密码" rules={[{ required: true, message: '请输入新密码' },
        { min: 6, max: 1024, message: '请输入 6 至 1024 个字符' }]}>
        <Input.Password autoComplete="new-password" placeholder="至少 6 个字符" maxLength={1024} />
      </Form.Item>
    </Form>
  </Modal>;
}
