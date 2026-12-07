import { useDialogFocus } from '@/shared/hooks/useDialogFocus';
import { Alert, Button, Descriptions, Drawer, Input, Modal, Space, Spin, Timeline, message } from 'antd';
import { useRef, useState, type ReactNode } from 'react';
import { isApiError } from '@/shared/api/client';
import styles from './index.less';
import type { Dayjs } from 'dayjs';
import { BeijingDatePicker } from '@/shared/components/BeijingDatePicker';
import { formatBeijingTime, paymentTimestamp } from '@/shared/utils/beijingTime';
import { downloadPaymentFile, readFile, requests, states, type ActionBody, type PaymentFilePurpose, type ProjectOption, type RequestDetail } from '@/domains/finance/requests';
import { useReadQuery } from '@/shared/hooks/useReadQuery';
import PaymentForm, { AttachmentField, type FormFields } from './PaymentForm';

export type DialogMode = 'create' | 'detail' | 'review' | 'pay' | 'withdraw' | 'resubmit';
type Props = { mode: DialogMode; projects: ProjectOption[]; close: () => void; saved: () => void };
const titles = { create:'发起付款申请', detail:'付款单详情', review:'审核付款申请', pay:'登记付款', withdraw:'撤回付款申请？', resubmit:'补充付款资料' };

function PaymentHistory({ detail }: { detail: RequestDetail }) {
  return <section className={styles.paymentHistory}><h3>处理记录</h3>{detail.history.length ? <Timeline items={detail.history.map(event => ({
    children: <><strong>{event.action}</strong> · {event.actor} · {formatBeijingTime(event.createdAt)}{event.note && <p>{event.note}</p>}
      {event.snapshot && <details><summary>查看本次提交资料</summary><p>{[event.snapshot.project,event.snapshot.creatorName,
        event.snapshot.method,event.snapshot.currency + ' ' + event.snapshot.amount,event.snapshot.country,
        event.snapshot.urgent ? '加急' : '正常',event.snapshot.month,event.snapshot.remark].filter(Boolean).join(' · ')}</p></details>}</>,
  }))} /> : <p>历史处理记录未留存</p>}</section>;
}
function DetailGroup({ title, fields }: { title: string; fields: [string, ReactNode][] }) {
  return <section><h3>{title}</h3><dl>{fields.map(([label, value]) =>
    <div key={label}><dt>{label}</dt><dd>{value || '—'}</dd></div>)}</dl></section>;
}

function PaymentRecord({ detail, full }: { detail: RequestDetail; full: boolean }) {
  const payeeInfo = detail.payeeInfo ? <span className={styles.payeeInfo}>{detail.payeeInfo}</span> : '未记录';
  function attachmentLink(file: RequestDetail['files'][number]) {
    const label = file.purpose === 'receipt' ? '查看付款凭证' : '查看合作附件';
    return <Button key={file.purpose} type="link" onClick={() => downloadPaymentFile(detail.id, file.purpose)}>
      {label} · {file.name}</Button>;
  }
  function attachment(purpose: PaymentFilePurpose) {
    const file = detail.files.find(item => item.purpose === purpose);
    return file ? attachmentLink(file) : '未上传';
  }
  if (full) {
    const paid = detail.state === 'paid';
    const responsible = { paid: '已完成', pending: '财务审批', approved: '财务登记', returned: detail.applicant, withdrawn: detail.applicant };
    return <div className={styles.recordGroups}>
      <div className={styles.recordStatus + ' ' + styles[detail.state]}>
        {states[detail.state]} · {paid ? '查看归档资料和审批进度' : responsible[detail.state]}</div>
      <DetailGroup title="申请与审批" fields={[
        ['申请编号', detail.applicationNo], ['申请状态', states[detail.state]],
        ['审批流程', detail.history.length ? detail.history.map(event => event.action).join(' → ') : states[detail.state]],
        ['发起人', detail.applicant], ['当前处理人', responsible[detail.state]], ['加急/正常', detail.urgent ? '加急' : '正常'],
      ]} />
      <DetailGroup title="付款资料" fields={[
        ['收款人', detail.creatorName], ['红人国家', detail.country], ['付款金额', detail.amount], ['付款币种', detail.currency],
        ['付款方式', detail.method], ['项目名称', detail.project], ['红人付款信息', payeeInfo],
        ['备注', detail.remark],
      ]} />
      <DetailGroup title="归档信息" fields={[
        ['发起时间', formatBeijingTime(detail.createdAt)], ['完成时间', formatBeijingTime(detail.paidAt)],
        ['合作月份/完成月份', [detail.cooperationMonth || '—', detail.paidAt ? formatBeijingTime(detail.paidAt, 'month') : '—'].join(' / ')],
        ['日期', detail.paidAt && formatBeijingTime(detail.paidAt, 'date')],
        ['达人合作截图', attachment('cooperation')], ['付款凭证（如有）', attachment('receipt')],
      ]} />
    </div>;
  }
  const fields: [string, ReactNode][] = [
    ['申请编号',detail.applicationNo],['申请状态',states[detail.state]],['收款人',detail.creatorName],['发起人',detail.applicant],
    ['付款方式',detail.method],['付款金额',detail.currency + ' ' + detail.amount],['项目名称',detail.project],
    ['红人付款信息',payeeInfo],
  ];
  return <><Descriptions title="申请及收款资料" column={2} size="small" items={fields.map(([label,value]) => ({
    key: label, label,children:value || '—',
  }))} /><Space wrap>{detail.files.map(attachmentLink)}</Space></>;
}
function Editor({ mode, detail, projects, close, saved, stale }: Props & { detail?: RequestDetail; stale?: () => void }) {
  const [reason,setReason] = useState('');
  const [returning,setReturning] = useState(false);
  const [paidAt,setPaidAt] = useState<Dayjs | null>(null);
  const [receipt,setReceipt] = useState<File>();
  const [error,setError] = useState('');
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
      if (attachment && attachment.size > 5 * 1024 * 1024) throw new Error('请选择 5 MiB 以内的附件');
      const payment = { ...rest, attachment:attachment ? await readFile(attachment) : undefined };
      return detail ? act({ action:'resubmit',version:detail.version,payment }) : requests.create(payment,key(JSON.stringify(payment)));
    });
  }
  const cancel = <Button type={mode === 'detail' ? 'primary' : 'default'} onClick={close} disabled={busy}>{mode === 'detail' ? '关闭' : '取消'}</Button>;
  const errorView = error && <Alert type="error" showIcon message={error} />;
  const reviewingAgain = mode === 'review' && detail?.history.some(event => event.action === '修改并重提');
  const title = returning ? '填写退回原因' : reviewingAgain ? '再次审核付款申请' : titles[mode];
  if (mode === 'create' || mode === 'resubmit' || mode === 'detail') {
    const editing = mode !== 'detail';
    return <Drawer open rootClassName={editing ? undefined : styles.detailDrawer} width={editing ? 654 : 700}
      title={editing ? title : <>{title}<small>{detail?.applicationNo} · {detail?.project}</small></>} onClose={close} closable={!busy} keyboard={!busy} maskClosable={!busy}
      footer={<Space style={{ display:'flex',justifyContent:'flex-end' }}>{cancel}{editing &&
        <Button type="primary" form="payment-form" htmlType="submit" loading={busy}>{mode === 'create' ? '提交申请' : '重新提交'}</Button>}</Space>}>
      {errorView}{editing ? <PaymentForm projects={projects} detail={detail} disabled={busy} submit={submit} /> : detail && <PaymentRecord detail={detail} full />}
      {detail && <PaymentHistory detail={detail} />}
    </Drawer>;
  }
  if (!detail) return null;
  const { version } = detail;
  const approve = () => mutate(() => requests.act(detail.id,{ action:'approve',version },key('approve')));
  return <Modal open centered className={styles.paymentAction} width={mode === 'pay' ? 652 : 672} title={<>{title}<small>{detail.applicationNo} · {detail.project}</small></>} onCancel={close} closable={!busy}
    keyboard={!busy} maskClosable={!busy} footer={<Space>{cancel}
      {mode === 'review' && (returning ? <Button type="primary" disabled={!reason.trim()} loading={busy}
        onClick={() => mutate(async () => act({ action:'return',version,reason }))}>确认退回</Button> : <>
        <Button disabled={busy} onClick={() => setReturning(true)}>退回补充</Button><Button type="primary" loading={busy} onClick={approve}>通过审核</Button></>)}
      {mode === 'withdraw' && <Button type="primary" loading={busy} onClick={() => mutate(async () => act({ action:'withdraw',version }))}>确认撤回</Button>}
      {mode === 'pay' && <Button type="primary" loading={busy} disabled={!paidAt} onClick={() => mutate(async () => {
        if (receipt && receipt.size > 5*1024*1024) throw new Error('凭证不能超过 5 MiB');
        return act({ action:'pay',version,paidAt:paymentTimestamp(paidAt!),receipt:receipt ? await readFile(receipt) : undefined });
      })}>确认登记</Button>}</Space>}>
    {errorView}<PaymentRecord detail={detail} full={false} />
    {returning && <label>退回原因<Input.TextArea aria-label="退回原因" maxLength={1000} value={reason} onChange={e => setReason(e.target.value)} /></label>}
    {mode === 'review' && detail.history.length > 1 && <PaymentHistory detail={detail} />}
    {mode === 'withdraw' && <Alert showIcon message="撤回后可修改付款资料，再重新提交审核。若已登记付款，本次撤回会被拒绝。" />}
    {mode === 'pay' && <Space direction="vertical"><Alert showIcon message="请在实际付款完成后登记。登记后记录进入已付款。" />
      <label>付款完成时间（北京时间） <BeijingDatePicker aria-label="付款完成时间" showTime value={paidAt} onChange={setPaidAt} /></label>
      <label>付款凭证（选填） <AttachmentField value={receipt} onChange={setReceipt} /></label></Space>}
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
