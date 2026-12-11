import type { ReactNode } from 'react';
import { ConfigProvider } from 'antd';
import { t } from '@/shared/messages';
import { PageTitle } from '@/shared/components/PageHeader';
import { PageLayout } from '@/shared/components/PageLayout';
import styles from '@/pages/Login/index.less';

type AuthFrameProps = {
  title: string;
  children: ReactNode;
  passwordChange?: boolean;
};

export function AuthFrame({ title, children, passwordChange = false }: AuthFrameProps) {
  return (
    <ConfigProvider
      button={{ autoInsertSpace: false }}
      theme={{
        components: { Button: { primaryShadow: 'none' } },
        token: {
          colorPrimary: '#1b2144',
          borderRadius: 6,
          colorBorder: '#dde2eb',
          colorText: '#253047',
          colorTextSecondary: '#505a70',
          colorTextPlaceholder: '#505a70',
          fontFamily: 'inherit',
          controlHeightLG: 43,
          borderRadiusLG: 6,
        },
      }}
    >
      <PageLayout as="div" className={styles.page}>
        <aside className={styles.brand}>
          <div className={styles.brandMark} aria-hidden="true">
            <i />
          </div>
          <strong>JUMOON</strong>
          <p>{t('auth.brandSub')}</p>
        </aside>
        <main className={styles.panel}>
          <div className={`${styles.formWrap} ${passwordChange ? styles.passwordChange : ''}`}>
            <PageTitle>{title}</PageTitle>
            {children}
          </div>
        </main>
      </PageLayout>
    </ConfigProvider>
  );
}
