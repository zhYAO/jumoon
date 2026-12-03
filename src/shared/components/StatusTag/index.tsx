import { t } from '@/shared/messages';
import { Tag } from 'antd';
import { STATUS } from '@/shared/constants/status';

type Props = {
  value?: number;
};

/** 通用启停状态标签 */
export function StatusTag({ value }: Props) {
  if (value === STATUS.ENABLE) {
    return <Tag color="success">{t('common.enabled')}</Tag>;
  }
  if (value === STATUS.DISABLE) {
    return <Tag>{t('common.disabled')}</Tag>;
  }
  return <Tag>{t('common.empty')}</Tag>;
}
