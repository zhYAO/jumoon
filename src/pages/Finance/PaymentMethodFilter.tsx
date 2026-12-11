import { DownOutlined } from '@ant-design/icons';
import { Button, Checkbox, Popover } from 'antd';
import { useState } from 'react';
import { methods } from '@/domains/finance/requests';
import styles from './index.less';

export default function PaymentMethodFilter({ value, apply }: { value?: string; apply: (value: string) => void }) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<string[]>([]);
  const label = (method: string) => method === 'Bank' ? '银行付款' : method;
  const selected = value ? value.split(',') : [];
  const content = <div className={`${styles.methodOptions} jumoon-checkbox-options`}>
    <strong>选择付款方式</strong>
    <Checkbox.Group value={draft} onChange={values => setDraft(methods.filter(method => values.includes(method)))}>
      {methods.map(method => <Checkbox key={method} value={method}>{label(method)}</Checkbox>)}
    </Checkbox.Group>
    <footer><small>已选 {draft.length} 种</small><Button onClick={() => setDraft([])}>清空</Button>
      <Button type="primary" onClick={() => { apply(draft.join(',')); setOpen(false); }}>应用</Button></footer>
  </div>;
  return <Popover trigger="click" placement="bottomLeft" arrow={false} open={open} content={content}
    onOpenChange={next => { if (next) setDraft(selected); setOpen(next); }}>
    <Button className={styles.methodTrigger} aria-label="付款方式" aria-expanded={open}>
      {selected.length ? selected.map(label).join('、') : '全部方式'}<DownOutlined />
    </Button>
  </Popover>;
}
