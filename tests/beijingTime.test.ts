import { describe, expect, it, vi } from 'vitest';
import dayjs from 'dayjs';
import { beijingDateRange, beijingNow, formatBeijingTime, paymentTimestamp } from '../src/shared/utils/beijingTime';

describe('北京时间', () => {
  it.each(['2024-02-29T23:59:59', '2026-01-01T00:00:00', '2026-03-08T02:30:00', '2026-11-01T01:30:00'])(
    '手工登记 %s 不受本地跨年、闰日和夏令时切换影响', value => {
      expect(Date.parse(paymentTimestamp(dayjs.utc(value)))).toBe(Date.parse(value + '+08:00'));
    },
  );

  it('跨月记录按北京日期、月份和分钟展示', () => {
    const instant = '2026-11-30T16:30:00Z';
    expect(formatBeijingTime(instant)).toBe('2026-12-01 00:30');
    expect(formatBeijingTime(instant, 'date')).toBe('2026-12-01');
    expect(formatBeijingTime(instant, 'month')).toBe('2026-12');
    expect(formatBeijingTime(null)).toBe('未记录');
  });

  it('此刻与手工输入的北京时间都对应同一实际时刻', () => {
    vi.useFakeTimers();
    try {
      vi.setSystemTime(new Date('2026-03-07T18:30:00Z'));
      const now = beijingNow();
      expect(now.format('YYYY-MM-DD HH:mm')).toBe('2026-03-08 02:30');
      expect(Date.parse(paymentTimestamp(now))).toBe(Date.now());
      const input = dayjs.utc('2026-03-08 02:30');
      expect(paymentTimestamp(input)).toBe(paymentTimestamp(now));
    } finally {
      vi.useRealTimers();
    }
  });

  it('按北京自然日覆盖日志当日最后一微秒', () => {
    const range = beijingDateRange(dayjs.utc('2026-11-25'), dayjs.utc('2026-12-01'));
    expect(range).toEqual({
      beginTime: '2026-11-25T00:00:00+08:00',
      endTime: '2026-12-01T23:59:59.999999+08:00',
    });
  });
});
