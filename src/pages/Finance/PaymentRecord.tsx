import { CheckCircleOutlined } from '@ant-design/icons';
import { Button, Tag, Timeline } from 'antd';
import { useMemo, useState, type ReactNode } from 'react';
import { states, type PaymentSnapshot, type RequestDetail } from '@/domains/finance/requests';
import { formatAmount } from '@/domains/finance/paymentDraft';
import { formatBeijingTime } from '@/shared/utils/beijingTime';
import { CooperationScreenshot, storedScreenshot } from './CooperationScreenshot';
import PaymentAttachment from './PaymentAttachment';
import styles from './index.less';

type Event = RequestDetail['history'][number];

function SubmittedFields({ label, snapshot }: { label: string; snapshot: PaymentSnapshot }) {
  return <details><summary>{label}</summary>
    <p>{[snapshot.project, '达人 ' + snapshot.creatorName, '收款人 ' + (snapshot.payeeName || snapshot.creatorName),
      snapshot.method, snapshot.currency + ' ' + formatAmount(snapshot.amount), snapshot.country,
      snapshot.urgent ? '加急' : '正常', snapshot.cooperationDate && '合作日期 ' + snapshot.cooperationDate,
      snapshot.cooperationCompletedDate && '合作完成日期 ' + snapshot.cooperationCompletedDate,
      snapshot.month && '原合作月份 ' + snapshot.month, snapshot.remark].filter(Boolean).join(' · ')}</p>
  </details>;
}

function EventSummary({ event }: { event: Event }) {
  return <><strong>{event.action}</strong> · {event.actor} · {formatBeijingTime(event.createdAt)}
    {event.note && <p>{event.note}</p>}</>;
}

export function PaymentHistory({ detail }: { detail: RequestDetail }) {
  const [expanded, setExpanded] = useState(false);
  const latest = detail.history.at(-1);
  return <section className={styles.paymentHistory}>
    <h3>处理记录</h3>
    {!latest ? <p>历史处理记录未留存</p> : <>
      <div className={styles.historySummary}>
        {!expanded && <span><CheckCircleOutlined /> <EventSummary event={latest} /></span>}
        <Button type="link" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          {expanded ? '收起记录' : '查看全部记录'}
        </Button>
      </div>
      {expanded && <Timeline items={detail.history.map(event => ({
        children: <>
          <EventSummary event={event} />
          {event.snapshot?.previous && <SubmittedFields label="查看重提前资料" snapshot={event.snapshot.previous} />}
          {event.snapshot && <SubmittedFields snapshot={event.snapshot}
            label={event.action === '导入付款明细表' ? '查看本次导入资料' : '查看本次提交资料'} />}
        </>,
      }))} />}
    </>}
  </section>;
}

type Field = [string, ReactNode, number?];

function Fields({ fields }: { fields: Field[] }) {
  return <dl>{fields.map(([label, value, span]) =>
    <div key={label} style={span ? { gridColumn: 'span ' + span } : undefined}>
      <dt>{label}</dt><dd>{value || '—'}</dd>
    </div>)}</dl>;
}

export function PaymentRecord({ detail, full }: { detail: RequestDetail; full: boolean }) {
  const screenshot = useMemo(() => storedScreenshot(detail), [detail]);
  const cooperation = detail.files.find(file => file.purpose === 'cooperation');
  const receipt = detail.files.find(file => file.purpose === 'receipt');
  const proof = screenshot ? <CooperationScreenshot value={screenshot} />
    : cooperation ? <PaymentAttachment id={detail.id} purpose="cooperation">查看历史附件 · {cooperation.name}</PaymentAttachment>
      : '未上传';
  const payeeInfo = detail.payeeInfo ? <span className={styles.payeeInfo}>{detail.payeeInfo}</span> : '未记录';
  const responsible = { paid: '已完成', pending: '财务审批', approved: '财务登记', returned: detail.applicant, withdrawn: detail.applicant };
  const people: Field[] = [['达人名称', detail.creatorName], ['收款人', detail.payeeName]];
  const dates: Field[] = [
    ['合作日期', detail.cooperationDate], ['合作完成日期', detail.cooperationCompletedDate],
    ...(!detail.cooperationDate && detail.cooperationMonth ? [['原合作月份', detail.cooperationMonth] as Field] : []),
  ];
  const amount: Field = ['付款金额', detail.currency + ' ' + formatAmount(detail.amount)];
  if (!full) return <section className={styles.review}>
    <h3>申请及收款资料<Tag className={styles[detail.state]} bordered={false}>{states[detail.state]}</Tag></h3>
    <Fields fields={[
      ...people, ...dates, ['发起人', detail.applicant], ['达人国家', detail.country],
      ['付款方式', detail.method], amount, ['收款信息', payeeInfo, 2],
      ...(detail.remark ? [['备注', detail.remark, 2] as Field] : []),
      ['达人合作截图', proof, 2],
    ]} />
  </section>;

  return <div className={styles.recordGroups}>
    <div className={styles.recordStatus + ' ' + styles[detail.state]}>
      {states[detail.state]} · {detail.state === 'paid' ? '查看归档资料和审批进度' : responsible[detail.state]}
    </div>
    <section><h3>申请与审批</h3><Fields fields={[
      ['申请编号', detail.applicationNo], ['发起人', detail.applicant], ['加急 / 正常', detail.urgent ? '加急' : '正常'],
      ['审批流程', detail.history.length ? detail.history.map(event => event.action).join(' → ') : states[detail.state], 2],
      ['当前处理人', responsible[detail.state]],
    ]} /></section>
    <section><h3>付款资料</h3><Fields fields={[
      ...people, ['达人国家', detail.country], ...dates, ['付款方式', detail.method],
      ['收款信息', payeeInfo], amount, ['备注', detail.remark],
    ]} /></section>
    <section><h3>归档信息</h3><Fields fields={[
      ['发起时间', formatBeijingTime(detail.createdAt)],
      ['付款完成时间', detail.paidAt && formatBeijingTime(detail.paidAt)],
      ['付款凭证', receipt ? <PaymentAttachment id={detail.id} purpose="receipt">查看凭证</PaymentAttachment> : '未上传'],
      ['达人合作截图', proof, 3],
    ]} /></section>
  </div>;
}
