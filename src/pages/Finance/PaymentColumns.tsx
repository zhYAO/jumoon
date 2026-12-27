import type { TableColumnsType } from 'antd';
import { formatAmount } from '@/domains/finance/paymentDraft';
import type { Payment } from '@/domains/finance/queries';
import type { RequestRow } from '@/domains/finance/requests';
import { TableText } from '@/shared/components/TableText';
import styles from './index.less';

export function paymentColumns<Row extends RequestRow | Payment>(project: (row: Row) => string | undefined): TableColumnsType<Row> {
  return [
    { title: '项目名称', render: (_, row) => <TableText className={styles.project}>{project(row) || '—'}</TableText> },
    { title: <>达人<span className={styles.pairedPerson}> / 发起人</span></>, render: (_, row) =>
      <div className={styles.stacked}>
        <TableText className={styles.creator}>{row.creatorName}</TableText>
        <small className={styles.pairedPerson} title="发起人"><TableText className={styles.applicant}>{row.applicant}</TableText></small>
      </div> },
    { title: '发起人', className: styles.separateApplicant,
      render: (_, row) => <TableText className={styles.applicant}>{row.applicant}</TableText> },
    { title: '付款方式', dataIndex: 'method' },
    { title: <>合作<span className={styles.pairedDate}> / 完成</span>日期</>, className: styles.day,
      render: (_, row) => <div className={styles.stacked}>
        <span title="合作日期">{row.cooperationDate || '—'}</span>
        <small className={styles.pairedDate} title="合作完成日期">{row.cooperationCompletedDate || '—'}</small>
      </div> },
    { title: '合作完成日期', className: `${styles.day} ${styles.completion}`, render: (_, row) => row.cooperationCompletedDate || '—' },
    { title: '付款金额', align: 'right', render: (_, row) => <div className={styles.stacked}>
      <span>{formatAmount(row.amount)}</span><small>{row.currency}</small>
    </div> },
  ];
}
