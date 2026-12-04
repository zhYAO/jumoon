import { Input } from 'antd';
import { useState } from 'react';

export default function PaymentSearch({ name, placeholder, value = '', apply }: {
  name: string; placeholder: string; value?: string; apply: (keyword: string) => void;
}) {
  const [draft, setDraft] = useState(value);
  return <label>搜索<Input aria-label={name} type="search" enterKeyHint="search" placeholder={placeholder}
    value={draft} allowClear onPressEnter={event => { if (!event.nativeEvent.isComposing) apply(draft.trim()); }}
    onChange={event => {
      setDraft(event.target.value);
      if (!event.target.value && value) apply('');
    }} /></label>;
}
