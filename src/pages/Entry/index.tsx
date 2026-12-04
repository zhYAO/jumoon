import { useAuth } from '@/domains/iam/hooks/useAuth';
import { t } from '@/shared/messages';
import { PageTitle } from '@/shared/components/PageHeader';
import styles from './index.less';

export default function EntryPage() {
  const { logout, loading } = useAuth();
  return (
    <section className={styles.empty}>
      <PageTitle>{t('auth.noMenus')}</PageTitle>
      <button type="button" disabled={loading} onClick={logout}>
        {t('layout.logout')}
      </button>
    </section>
  );
}
