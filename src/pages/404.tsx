import { t } from '@/shared/messages';
import { history } from '@umijs/max';
import StaffGate from '@/domains/iam/components/StaffGate';
import { PageTitle } from '@/shared/components/PageHeader';
import { PageLayout } from '@/shared/components/PageLayout';
import styles from './404.less';

export default function NotFoundPage() {
  return (
    <StaffGate notFound>
      <PageLayout as="main" className={styles.page}>
        <strong className={styles.brand}>JUMOON</strong>
        <section className={styles.message}>
          <div className={styles.code}>404</div>
          <PageTitle>{t('layout.notFound')}</PageTitle>
          <button onClick={() => history.push('/')}>{t('layout.backHome')}</button>
        </section>
      </PageLayout>
    </StaffGate>
  );
}
