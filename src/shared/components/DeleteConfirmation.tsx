import { Alert, Modal, message } from 'antd';
import { useRef, useState, type ReactNode } from 'react';
import { useDialogFocus } from '@/shared/hooks/useDialogFocus';

type Props = {
  subject: string;
  action?: '删除' | '移出';
  title?: string;
  children: ReactNode;
  remove: () => Promise<unknown>;
  onCancel: () => void;
  onDeleted: () => void;
};

export function DeleteConfirmation({ subject, action = '删除', title, children, remove, onCancel, onDeleted }: Props) {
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
      setError(e instanceof Error ? e.message : action + '失败，请重试');
      return;
    }
    message.success(subject + '已' + action);
    onDeleted();
  }

  const detach = action === '移出';
  return <Modal open centered width={detach ? 516 : 584} className="jumoon-dialog" title={title ?? `确认删除${subject}？`}
    closable={detach && !busy}
    okText={'确认' + action} cancelText="取消" okButtonProps={{ danger: true, type: detach ? 'default' : 'primary', style: { minWidth: 116 } }}
    confirmLoading={busy} cancelButtonProps={{ disabled: busy }} keyboard={!busy} maskClosable={!busy}
    onCancel={() => { if (!pending.current) onCancel(); }} onOk={confirm}>
    <div style={{ overflowWrap: 'anywhere' }}>{children}</div>
    {error && <Alert type="error" showIcon message={error} />}
  </Modal>;
}
