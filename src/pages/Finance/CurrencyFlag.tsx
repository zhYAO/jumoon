// flag-icons 7.8.0, MIT (public/flag-icons-LICENSE.txt). Umi inlines small SVGs
// in the dashboard chunk. The large Mexican flag is fetched only when needed.
import au from '@/assets/currency-flags/au.svg';
import ca from '@/assets/currency-flags/ca.svg';
import cn from '@/assets/currency-flags/cn.svg';
import eu from '@/assets/currency-flags/eu.svg';
import gb from '@/assets/currency-flags/gb.svg';
import hk from '@/assets/currency-flags/hk.svg';
import jp from '@/assets/currency-flags/jp.svg';
import my from '@/assets/currency-flags/my.svg';
import sg from '@/assets/currency-flags/sg.svg';
import th from '@/assets/currency-flags/th.svg';
import us from '@/assets/currency-flags/us.svg';
import vn from '@/assets/currency-flags/vn.svg';
import styles from './dashboard.less';

const flags: Record<string, string> = {
  CNY: cn, USD: us, EUR: eu, AUD: au, CAD: ca, GBP: gb, HKD: hk,
  JPY: jp, SGD: sg, MYR: my, VND: vn, THB: th, MXN: '/currency-flags/mx.svg',
};

export function currencyFlag(currency: string) {
  const src = flags[currency];
  return src && <img className={styles.flag} alt="" width={20} height={15} src={src} />;
}
