import { useState } from 'react';
import { useAccess } from '@umijs/max';
import { Button } from 'antd';
import { requests, states, type RequestRow } from '@/domains/finance/requests';
import type { Payment } from '@/domains/finance/queries';
import { DeleteConfirmation } from '@/shared/components/DeleteConfirmation';

export function DeletePayment({ row, refresh }: { row: RequestRow | Payment; refresh: () => void }) {
  const [open, setOpen] = useState(false);
  const { canDeletePaidPayment } = useAccess();
  const id = 'requestId' in row ? row.requestId : row.id;
  const state = 'state' in row ? row.state : 'paid';
  const version = row.version;
  if (!row.canDelete || id == null || version == null || (state === 'paid' && !canDeletePaidPayment)) return null;
  return <>
    <Button type="link" size="small" danger onClick={() => setOpen(true)}>删除</Button>
    {open && <DeleteConfirmation subject="付款单" remove={() => requests.remove(id, version)}
      onCancel={() => setOpen(false)} onDeleted={() => { setOpen(false); refresh(); }}>
      <p><strong>{row.applicationNo} · {row.creatorName} · {row.currency} {row.amount}</strong></p>
      <p>当前状态为{states[state]}。删除后付款单将从列表和导出中移除，操作日志保留。</p>
      {state === 'paid' && <p><strong>这笔金额也会从财务看板扣除。删除系统记录不会退回已付资金。</strong></p>}
    </DeleteConfirmation>}
  </>;
}
