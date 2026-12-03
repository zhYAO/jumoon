import { t } from '@/shared/messages';
import { Button, Form, Input, message } from 'antd';
import { useEffect } from 'react';
import { useAuth } from '@/domains/iam/hooks/useAuth';
import { AuthFrame } from '@/domains/iam/components/AuthFrame';
import { takeLogoutReason } from '@/shared/utils/storage';
import styles from './index.less';

type LoginValues = {
  email: string;
  password: string;
};

export default function LoginPage() {
  const [form] = Form.useForm<LoginValues>();
  const { login, loading } = useAuth();

  useEffect(() => {
    const reason = takeLogoutReason();
    if (reason) {
      message.warning(reason);
    }
  }, []);

  const onFinish = async (values: LoginValues) => {
    try {
      await login(values);
    } catch (e: any) {
      message.error(e?.message || t('auth.loginFailed'));
    }
  };

  return (
    <AuthFrame title={t('auth.loginTitle')}>
      <p className={styles.hint}>{t('auth.loginHint')}</p>
      <Form
        form={form}
        className={styles.form}
        size="large"
        onFinish={onFinish}
        layout="vertical"
        requiredMark={false}
      >
        <Form.Item
          name="email"
          label={t('auth.email')}
          rules={[
            { required: true, message: t('auth.emailRequired') },
            { type: 'email', message: t('auth.emailInvalid') },
          ]}
        >
          <Input
            autoComplete="username"
            placeholder={t('auth.emailPlaceholder')}
            allowClear
          />
        </Form.Item>

        <Form.Item
          name="password"
          label={t('auth.password')}
          rules={[{ required: true, message: t('auth.passwordRequired') }]}
        >
          <Input.Password
            autoComplete="current-password"
            placeholder={t('auth.passwordPlaceholder')}
          />
        </Form.Item>

        <Form.Item className={styles.submitItem}>
          <Button
            type="primary"
            htmlType="submit"
            block
            className={styles.submit}
            loading={loading}
          >
            {t('auth.login')}
          </Button>
        </Form.Item>
      </Form>
    </AuthFrame>
  );
}
