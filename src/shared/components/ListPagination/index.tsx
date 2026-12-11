import { Pagination, type PaginationProps } from 'antd';
import { DEFAULT_PAGE_SIZE } from '@/shared/constants/pagination';
import { t } from '@/shared/messages';

type Props = PaginationProps & { total: number; unit?: string };

export function ListPagination({
  total, unit = '条', pageSize = DEFAULT_PAGE_SIZE, showSizeChanger = false, className, ...props
}: Props) {
  return <footer className={className ? `jumoon-list-pagination ${className}` : 'jumoon-list-pagination'}>
    <span>{t('common.listCount', { total, unit })}</span>
    <Pagination {...props} total={total} pageSize={pageSize} showSizeChanger={showSizeChanger} />
  </footer>;
}
