import { t } from '@/shared/messages';
import { Button, Form, Input, message } from 'antd';
import { useAuth } from '@/domains/iam/hooks/useAuth';
import { AuthFrame } from '@/domains/iam/components/AuthFrame';
import styles from '../Login/index.less';

type ChangePasswordValues = {
  oldPassword: string;
  newPassword: string;
  confirmPassword: string;
};

export default function ChangePasswordPage() {
  const [form] = Form.useForm<ChangePasswordValues>();
  const { logout, changePassword, loading: submitting } = useAuth();

  const onFinish = async (values: ChangePasswordValues) => {
    try {
      await changePassword({ oldPassword: values.oldPassword, newPassword: values.newPassword });
    } catch (error) {
      message.error(
        error instanceof Error ? error.message : t('auth.loginFailed'),
      );
    }
  };

  return (
    <AuthFrame passwordChange title={t('auth.changePasswordTitle')}>
      <p className={styles.hint}>{t('auth.changePasswordHint')}</p>

      <Form
        form={form}
        className={styles.form}
        size="large"
        onFinish={onFinish}
        layout="vertical"
        requiredMark={false}
      >
        <Form.Item
          name="oldPassword"
          label={t('auth.oldPassword')}
          rules={[{ required: true, message: t('auth.oldPasswordRequired') }]}
        >
          <Input.Password
            autoComplete="current-password"
            placeholder={t('auth.oldPasswordPlaceholder')}
          />
        </Form.Item>

        <Form.Item
          name="newPassword"
          label={t('auth.newPassword')}
          rules={[
            { required: true, message: t('auth.newPasswordRequired') },
            { min: 6, message: t('auth.passwordMin') },
          ]}
        >
          <Input.Password
            autoComplete="new-password"
            placeholder={t('auth.newPasswordPlaceholder')}
          />
        </Form.Item>

        <Form.Item
          name="confirmPassword"
          label={t('auth.confirmPassword')}
          dependencies={['newPassword']}
          rules={[
            {
              required: true,
              message: t('auth.confirmPasswordRequired'),
            },
            ({ getFieldValue }) => ({
              validator(_, value) {
                if (!value || getFieldValue('newPassword') === value) {
                  return Promise.resolve();
                }
                return Promise.reject(new Error(t('auth.passwordMismatch')));
              },
            }),
          ]}
        >
          <Input.Password
            autoComplete="new-password"
            placeholder={t('auth.confirmPasswordPlaceholder')}
          />
        </Form.Item>

        <Form.Item className={styles.submitItem}>
          <Button
            type="primary"
            htmlType="submit"
            block
            className={styles.submit}
            loading={submitting}
          >
            {t('auth.changePasswordSubmit')}
          </Button>
        </Form.Item>
      </Form>

      <button type="button" className={styles.logoutLink} onClick={() => logout()}>
        {t('layout.logout')}
      </button>
    </AuthFrame>
  );
}
