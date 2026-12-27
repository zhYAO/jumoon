import { SearchOutlined } from '@ant-design/icons';
import { Button, Input } from 'antd';
import { useEffect, useState } from 'react';

export default function PaymentSearch({ name, placeholder, value = '', maxLength, apply }: {
  name: string; placeholder: string; value?: string; maxLength?: number; apply: (keyword: string) => void;
}) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  return <label>搜索<Input aria-label={name} type="search" enterKeyHint="search" placeholder={placeholder}
    suffix={<Button size="small" type="text" aria-label="查询" icon={<SearchOutlined />} onClick={() => apply(draft.trim())} />}
    value={draft} maxLength={maxLength} allowClear onPressEnter={event => { if (!event.nativeEvent.isComposing) apply(draft.trim()); }}
    onChange={event => {
      setDraft(event.target.value);
      if (!event.target.value && value) apply('');
    }} /></label>;
}
