import type { ReactNode } from 'react';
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
  );
}
