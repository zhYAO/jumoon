import { DatePicker } from 'antd';
import dayjs from 'dayjs';
import dayjsConfig from 'rc-picker/es/generate/dayjs';
import { beijingNow } from '@/shared/utils/beijingTime';

export const BeijingDatePicker = DatePicker.generatePicker({
  ...dayjsConfig,
  getNow: beijingNow,
  getFixedDate: value => dayjs.utc(value),
  locale: {
    ...dayjsConfig.locale,
    parse: (_locale, text, formats) => {
      for (const format of formats) {
        const parsed = dayjs.utc(text, format, true);
        if (parsed.isValid()) return parsed;
      }
      return null;
    },
  },
});
