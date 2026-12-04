import { Pagination } from 'antd';
import styles from './index.less';

export default function PaymentPagination({ current, total, change }: {
  current: number; total: number; change: (page: number) => void;
}) {
  return <footer className={styles.paymentPagination}><span>共 {total} 条记录</span>
    <Pagination size="small" current={current} total={total} pageSize={20} showSizeChanger={false} onChange={change} />
  </footer>;
}
