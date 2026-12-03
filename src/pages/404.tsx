import { t } from '@/shared/messages';
import { history } from '@umijs/max';
import StaffGate from '@/domains/iam/components/StaffGate';
import styles from './404.less';

export default function NotFoundPage() {
  return (
    <StaffGate notFound>
      <main className={styles.page}>
        <strong className={styles.brand}>JUMOON</strong>
        <section className={styles.message}>
          <div className={styles.code}>404</div>
          <h1>{t('layout.notFound')}</h1>
          <p>{t('layout.notFoundHint')}</p>
          <button onClick={() => history.push('/')}>{t('layout.backHome')}</button>
        </section>
      </main>
    </StaffGate>
  );
}
