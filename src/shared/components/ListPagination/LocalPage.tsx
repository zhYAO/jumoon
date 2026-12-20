import { useState, type ReactNode } from 'react';
import { ListPagination } from './index';
import { DEFAULT_PAGE_SIZE } from '@/shared/constants/pagination';

type Props<T> = {
  rows: T[];
  label: string;
  disabled?: boolean;
  filter?: string;
  className: string;
  children: (page: T[]) => ReactNode;
};

/** 仅分页显示本地列表，切换条数或筛选条件时回到第一页。 */
export function LocalPage<T>({ rows, label, disabled, className, filter, children }: Props<T>) {
  const [size, setSize] = useState(DEFAULT_PAGE_SIZE);
  const [position, setPosition] = useState({ page: 1, filter });
  const page = position.filter === filter ? Math.min(position.page, Math.ceil(rows.length / size) || 1) : 1;
  if (position.filter !== filter) setPosition({ page: 1, filter });
  return <>
    <div key={[page, size, filter].join('-')} className={className}
      role="region" aria-label={label} tabIndex={0}>
      {children(rows.slice((page - 1) * size, page * size))}
    </div>
    <ListPagination compact current={page} pageSize={size} total={rows.length} disabled={disabled}
      label={label + '每页条数'} onChange={(next, nextSize) => {
        setSize(nextSize);
        setPosition({ page: next, filter });
      }} />
  </>;
}
