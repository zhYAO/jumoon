import { Pagination, Select } from 'antd';
import { DEFAULT_PAGE_SIZE, PAGE_SIZE_OPTIONS } from '@/shared/constants/pagination';
import { t } from '@/shared/messages';

type Props = {
  current: number;
  total: number;
  pageSize: number;
  unit?: string;
  className?: string;
  label?: string;
  disabled?: boolean;
  compact?: boolean;
  onChange: (page: number, size: number) => void;
};

const options = PAGE_SIZE_OPTIONS.map(value => ({ value, label: `${value} 条 / 页` }));

export function ListPagination({
  current, total, pageSize, unit = '条', label = '每页条数', disabled, onChange, compact, className = '',
}: Props) {
  if (compact && total <= DEFAULT_PAGE_SIZE && pageSize === DEFAULT_PAGE_SIZE) return null;
  return <footer className={`jumoon-list-pagination ${compact ? 'jumoon-list-pagination-compact' : ''} ${className}`}>
    <span>{t('common.listCount', { total, unit })}</span>
    <div className="jumoon-pagination-controls">
      <Select aria-label={label} className="jumoon-page-size" options={options} value={pageSize}
        disabled={disabled} onChange={size => onChange(1, size)} />
      <Pagination current={current} total={total} pageSize={pageSize} disabled={disabled}
        showSizeChanger={false} showLessItems responsive onChange={page => onChange(page, pageSize)} />
    </div>
  </footer>;
}
