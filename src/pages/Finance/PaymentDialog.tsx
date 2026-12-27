import { useDialogFocus } from '@/shared/hooks/useDialogFocus';
import { Alert, Button, Drawer, Input, Modal, Space, Spin, message } from 'antd';
import { useRef, useState } from 'react';
import { isApiError } from '@/shared/api/client';
import styles from './index.less';
import type { Dayjs } from 'dayjs';
import { BeijingDatePicker } from '@/shared/components/BeijingDatePicker';
import { paymentTimestamp } from '@/shared/utils/beijingTime';
import { PaymentHistory, PaymentRecord } from './PaymentRecord';
import { ReceiptField } from './CooperationScreenshot';
import { readFile, requests, type ActionBody, type ProjectOption, type RequestDetail } from '@/domains/finance/requests';
import { useReadQuery } from '@/shared/hooks/useReadQuery';
import PaymentForm, { type FormFields } from './PaymentForm';

export type DialogMode = 'create' | 'detail' | 'review' | 'pay' | 'withdraw' | 'resubmit';
type Props = { mode: DialogMode; projects: ProjectOption[]; close: () => void; saved: () => void };
const titles = { create:'发起付款申请', detail:'付款单详情', review:'审核付款申请', pay:'登记付款', withdraw:'撤回付款申请？', resubmit:'补充付款资料' };

function Editor({ mode, detail, projects, close, saved, stale }: Props & { detail?: RequestDetail; stale?: () => void }) {
  const [reason,setReason] = useState('');
  const [returning,setReturning] = useState(false);
  const [paidAt,setPaidAt] = useState<Dayjs | null>(null);
  const [calendarOpen, setCalendarOpen] = useState(false);
  const [receipt,setReceipt] = useState<File>();
  const [error,setError] = useState('');
  const clearError = () => setError('');
  const [busy,setBusy] = useState(false);
  const running = useRef(false);
  const operation = useRef({ signature:'', key:'' });
  function key(signature: string) {
    if (operation.current.signature !== signature) operation.current = { signature, key:crypto.randomUUID() };
    return operation.current.key;
  }
  async function mutate(run: () => Promise<unknown>) {
    if (running.current) return;
    running.current = true;
    setBusy(true); setError('');
    try { await run(); message.success('操作成功'); saved(); }
    catch (e) {
      if (isApiError(e) && e.code === 409 && stale) stale();
      else setError(e instanceof Error ? e.message : '提交失败，请重试');
    }
    finally { running.current = false; setBusy(false); }
  }
  function act(data: ActionBody) {
    if (detail) return requests.act(detail.id,data,key(JSON.stringify(data)));
  }
  function submit(values: FormFields) {
    void mutate(async () => {
      const { attachment, ...rest } = values;
      const payment = { ...rest, attachment:attachment instanceof File ? await readFile(attachment) : undefined };
      return detail ? act({ action:'resubmit',version:detail.version,payment }) : requests.create(payment,key(JSON.stringify(payment)));
    });
  }
  const cancel = <Button type={mode === 'detail' ? 'primary' : 'default'} onClick={close} disabled={busy}>{mode === 'detail' ? '关闭' : '取消'}</Button>;
  const errorView = error && <Alert type="error" showIcon message={error} />;
  const reviewingAgain = mode === 'review' && detail?.history.some(event => event.action === '修改并重提');
  const title = returning ? '填写退回原因' : reviewingAgain ? '再次审核付款申请'
    : mode === 'resubmit' && detail?.state === 'withdrawn' ? '修改并重新提交' : titles[mode];
  if (mode === 'create' || mode === 'resubmit' || mode === 'detail') {
    const editing = mode !== 'detail';
    return <Drawer open rootClassName={editing ? styles.formDrawer : styles.detailDrawer} width={editing ? 654 : 700}
      title={editing ? title : <>{title}<small>{detail?.applicationNo} · {detail?.project}</small></>} onClose={close} closable={!busy} keyboard={!busy && !calendarOpen} maskClosable={!busy}
      footer={<>{errorView}<Space size={12} style={{ display:'flex',justifyContent:'flex-end' }}>{cancel}{editing &&
        <Button type="primary" form="payment-form" htmlType="submit" loading={busy}>{busy ? '正在提交…' : mode === 'create' ? '提交申请' : '重新提交'}</Button>}</Space></>}>
      {editing ? <PaymentForm projects={projects} detail={detail} disabled={busy} submit={submit}
        onEdit={clearError} onCalendarChange={setCalendarOpen} /> : detail && <PaymentRecord detail={detail} full />}
      {detail && <PaymentHistory detail={detail} />}
    </Drawer>;
  }
  if (!detail) return null;
  const { version } = detail;
  const approve = () => mutate(() => requests.act(detail.id,{ action:'approve',version },key('approve')));
  return <Modal open centered className={styles.paymentAction} width={mode === 'pay' ? 652 : 672} title={<>{title}<small>{detail.applicationNo} · {detail.project}</small></>} onCancel={close} closable={!busy}
    keyboard={!busy && !calendarOpen} maskClosable={!busy} footer={<Space wrap size={12}>{cancel}
      {mode === 'review' && (returning ? <Button type="primary" disabled={!reason.trim()} loading={busy}
        onClick={() => mutate(async () => act({ action:'return',version,reason }))}>确认退回</Button> : <>
        <Button disabled={busy} onClick={() => { clearError(); setReturning(true); }}>退回补充</Button><Button type="primary" loading={busy} onClick={approve}>通过审核</Button></>)}
      {mode === 'withdraw' && <Button type="primary" loading={busy} onClick={() => mutate(async () => act({ action:'withdraw',version }))}>确认撤回</Button>}
      {mode === 'pay' && <Button type="primary" loading={busy} disabled={!paidAt} onClick={() => mutate(async () => {
        return act({ action:'pay',version,paidAt:paymentTimestamp(paidAt!),receipt:receipt ? await readFile(receipt) : undefined });
      })}>{busy ? '正在登记…' : '确认登记'}</Button>}</Space>}>
    {errorView}<PaymentRecord detail={detail} full={false} />
    {returning && <label className={styles.reason}>退回原因<Input.TextArea rows={3} placeholder="请填写需要补充或调整的内容" aria-label="退回原因" maxLength={1000} value={reason} disabled={busy} onChange={e => { clearError(); setReason(e.target.value); }} /></label>}
    {mode === 'review' && detail.history.length > 1 && <PaymentHistory detail={detail} />}
    {mode === 'withdraw' && <Alert showIcon message="撤回后可修改付款资料，再重新提交审核。若已登记付款，本次撤回会被拒绝。" />}
    {mode === 'pay' && <>
      <p className={styles.payHint}>请在实际付款完成后登记，登记后记录将进入已付款。</p>
      <div className={styles.registration}>
        <label>付款完成时间（北京时间）
          <BeijingDatePicker aria-label="付款完成时间" showTime value={paidAt} disabled={busy}
            onOpenChange={setCalendarOpen} onChange={value => { clearError(); setPaidAt(value); }} />
        </label>
        <div>付款凭证（选填）<ReceiptField disabled={busy} value={receipt} onChange={file => { clearError(); setReceipt(file); }} /></div>
      </div>
      <p className={styles.payNote}>付款完成时间仅用于登记实际付款，不影响合作日期和合作完成日期。</p>
    </>}
  </Modal>;
}

export function ExistingPayment({ id,...props }: Props & { id: number }) {
  useDialogFocus();
  const { result,retry } = useReadQuery(requests.detail,id);
  const [conflict, setConflict] = useState(false);
  if ('data' in result) return <Editor {...props} mode={conflict ? 'detail' : props.mode} detail={result.data}
    close={conflict ? props.saved : props.close} stale={() => {
      message.warning('付款单状态已变更，已重新读取最新资料');
      setConflict(true);
      retry();
    }} />;
  return <Modal open centered title={titles[props.mode]} footer={null} onCancel={props.close}>
    {'error' in result ? <Alert type="error" message={result.error} action={<Button onClick={retry}>重试</Button>} /> : <Spin />}</Modal>;
}
export function NewPayment(props: Omit<Props,'mode'>) {
  useDialogFocus();
  return <Editor {...props} mode="create" />;
}
