import dayjs, { type Dayjs } from 'dayjs';
import utc from 'dayjs/plugin/utc';

dayjs.extend(utc);

const formatter = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
  hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
});
const length = { month: 7, date: 10, minute: 16, second: 19 };

export function formatBeijingTime(value: string | Date | null, precision: keyof typeof length = 'minute') {
  const date = new Date(value ?? '');
  return Number.isFinite(date.getTime()) ? formatter.format(date).slice(0, length[precision]) : '未记录';
}

// The picker uses UTC calendar arithmetic on Beijing wall-clock fields, even on a computer observing DST.
export function beijingNow() {
  return dayjs.utc(formatBeijingTime(new Date(), 'second'));
}

export function paymentTimestamp(wallClock: Dayjs) {
  return wallClock.format('YYYY-MM-DDTHH:mm:ss') + '+08:00';
}

export function beijingDateRange(start: Dayjs, end: Dayjs) {
  return {
    beginTime: start.format('YYYY-MM-DD') + 'T00:00:00+08:00',
    endTime: end.format('YYYY-MM-DD') + 'T23:59:59.999999+08:00',
  };
}
