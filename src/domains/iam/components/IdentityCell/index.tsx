import styles from './index.less';

type Props = { nickname: string | null; email: string; emailFirst?: boolean };

export function IdentityCell({ nickname, email, emailFirst }: Props) {
  const name = nickname || '未记录';
  const [primary, secondary] = emailFirst ? [email, name] : [name, email];
  return <div className={styles.identity}>
    <strong title={primary}>{primary}</strong>
    <small title={secondary}>{secondary}</small>
  </div>;
}
