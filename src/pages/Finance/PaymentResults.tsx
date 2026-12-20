import { Table, type TableProps } from 'antd';
import type { ReactNode } from 'react';
import { ListPagination } from '@/shared/components/ListPagination';
import styles from './index.less';

type Props<Row> = {
  title: string;
  description: string;
  actions?: ReactNode;
  label: string;
  className: string;
  loading: boolean;
  error?: ReactNode;
  emptyText: string;
  rows?: Row[];
  columns: TableProps<Row>['columns'];
  current: number;
  pageSize: number;
  total?: number;
  onPageChange: (pageNo: number, pageSize: number) => void;
};

export default function PaymentResults<Row extends { id: number }>({
  title, description, actions, label, className, loading, error, emptyText, rows, columns, current, total, pageSize, onPageChange,
}: Props<Row>) {
  const paginationClass = total == null
    ? `${styles.paymentPagination} ${styles.paymentPaginationPending}`
    : styles.paymentPagination;

  return <section className={`jumoon-directory-results ${styles.paymentResults}`}>
    <header>
      <div><h2>{title}</h2><p>{description}</p></div>
      {actions}
    </header>
    {error}
    <div key={current + '-' + pageSize} className={`jumoon-table-scroll ${className}`} role="region" aria-label={label} aria-busy={loading} tabIndex={0}>
      <Table<Row> rowKey="id" dataSource={rows} pagination={false} columns={columns} tableLayout="auto"
        loading={{ spinning: loading, delay: 150 }}
        locale={{ emptyText: loading || error ? () => null : emptyText }} />
    </div>
    <ListPagination className={paginationClass} current={current} total={total ?? 0}
      pageSize={pageSize} unit="条记录" onChange={onPageChange} />
  </section>;
}
