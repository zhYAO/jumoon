import { useAuth } from '@/domains/iam/hooks/useAuth';
import { t } from '@/shared/messages';
import styles from './index.less';

export default function EntryPage() {
  const { logout, loading } = useAuth();
  return (
    <section className={styles.empty}>
      <h1>{t('auth.noMenus')}</h1>
      <button type="button" disabled={loading} onClick={logout}>
        {t('layout.logout')}
      </button>
    </section>
  );
}
