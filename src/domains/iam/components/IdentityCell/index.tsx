import styles from './index.less';

type Props = { nickname: string | null; email: string };

export function IdentityCell({ nickname, email }: Props) {
  const name = nickname || '未记录';
  return <div className={styles.identity}>
    <strong title={name}>{name}</strong>
    <small title={email}>{email}</small>
  </div>;
}
