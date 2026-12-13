import { Alert, Modal, message } from 'antd';
import { useRef, useState, type ReactNode } from 'react';
import { useDialogFocus } from '@/shared/hooks/useDialogFocus';

type Props = {
  subject: string;
  children: ReactNode;
  remove: () => Promise<unknown>;
  onCancel: () => void;
  onDeleted: () => void;
};

export function DeleteConfirmation({ subject, children, remove, onCancel, onDeleted }: Props) {
  useDialogFocus();
  const pending = useRef(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  async function confirm() {
    if (pending.current) return;
    pending.current = true;
    setBusy(true);
    setError('');
    try {
      await remove();
    } catch (e) {
      pending.current = false;
      setBusy(false);
      setError(e instanceof Error ? e.message : '删除失败，请重试');
      return;
    }
    message.success(subject + '已删除');
    onDeleted();
  }

  return <Modal open centered width={584} className="jumoon-dialog" title={`确认删除${subject}？`}
    styles={{ mask: { background: 'rgba(27,33,68,.4)' } }} closable={false}
    okText="确认删除" cancelText="取消" okButtonProps={{ danger: true, style: { background: '#a13d4d', minWidth: 116 } }}
    confirmLoading={busy} cancelButtonProps={{ disabled: busy }} keyboard={!busy} maskClosable={!busy}
    onCancel={() => { if (!pending.current) onCancel(); }} onOk={confirm}>
    <div style={{ overflowWrap: 'anywhere' }}>{children}</div>
    {error && <Alert type="error" showIcon message={error} />}
  </Modal>;
}
