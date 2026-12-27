import { Alert, Button, Form, Input, InputNumber, Select } from 'antd';
import { useMemo, type KeyboardEvent, type ReactNode } from 'react';
import dayjs, { type Dayjs } from 'dayjs';
import { currencies, methods, requests, type PaymentFields, type ProjectOption, type RequestDetail } from '@/domains/finance/requests';
import { formatAmount, paymentDependents } from '@/domains/finance/paymentDraft';
import { BeijingDatePicker } from '@/shared/components/BeijingDatePicker';
import { useReadQuery } from '@/shared/hooks/useReadQuery';
import { useShortSelect } from '@/shared/hooks/useShortSelect';
import { CooperationScreenshot, storedScreenshot, type ScreenshotValue } from './CooperationScreenshot';
import styles from './paymentForm.less';

const required = [{ required: true, message: '请填写此项' }];
const options = (values: string[]) => values.map(value => ({ value, label: value }));
// 日期控件已在回车时确认输入，阻止浏览器同时提交整张表单。
function confirmDate(event: KeyboardEvent) {
  if (event.key === 'Enter') event.preventDefault();
}
const dayField = {
  getValueProps: (date?: string) => ({ value: date ? dayjs.utc(date) : null }),
  normalize: (value: Dayjs | null) => value?.format('YYYY-MM-DD') ?? null,
};
export type FormFields = Omit<PaymentFields, 'attachment'> & { attachment?: ScreenshotValue };

async function readMembers(id?: number) {
  return { id, names: id ? await requests.projectCreators(id) : [] };
}

export default function PaymentForm({ projects, detail, submit, disabled, onEdit, onCalendarChange }: {
  projects: ProjectOption[]; detail?: RequestDetail; submit: (values: FormFields) => void; disabled: boolean;
  onEdit: () => void;
  onCalendarChange: (open: boolean) => void;
}) {
  const [form] = Form.useForm<FormFields>();
  const methodMenu = useShortSelect();
  const projectId = Form.useWatch('projectId', form);
  const creator = Form.useWatch('creatorName', form);
  const payee = Form.useWatch('payeeName', form);
  const cooperationDate = Form.useWatch('cooperationDate', form);
  const { result, retry } = useReadQuery(readMembers, projectId);
  const names = 'data' in result && result.data.id === projectId ? result.data.names : undefined;
  const people = options(names ?? []);
  const unavailable = disabled || !names?.length;
  const selectMember = (role: string) => [
    { required: true, message: '请选择' + role },
    { validator: async (_: unknown, value: string) => {
      if (value && !names?.includes(value)) throw new Error('请重新选择当前项目的' + role);
    } },
  ];
  const stale = names && projectId && ((creator && !names.includes(creator)) || (payee && !names.includes(payee)));
  const reason = detail?.state === 'returned' ? detail.history.findLast(event => event.action === '退回补充') : undefined;
  const previous = detail && projectId === detail.projectId && creator === detail.creatorName;
  const screenshot = useMemo(() => storedScreenshot(detail), [detail]);
  const memberMenu = (menu: ReactNode) => <>
    <div className={styles.menuHint}>当前项目 · {people.length} 位达人
      <Button size="small" type="link" onMouseDown={e => e.preventDefault()} onClick={retry}>刷新</Button>
    </div>
    {menu}
  </>;
  const prompt = !projectId ? '请先选择项目' : names && !names.length ? '项目暂无达人' : '请选择达人';

  return <Form<FormFields> id="payment-form" form={form} layout="vertical" disabled={disabled} onFinish={submit}
    className={styles.form} scrollToFirstError={{ block: 'center' }}
    initialValues={detail ? { ...detail, payeeInfo: detail.payeeInfo ?? '', attachment: screenshot } : { urgent: false }}
    onValuesChange={changes => {
      onEdit();
      const reset = paymentDependents(changes);
      if (reset) form.setFieldsValue(reset);
    }}>
    {reason && <Alert showIcon type="info" message={'退回原因 · ' + reason.note} />}
    {!projects.length && <Alert showIcon message="暂无可选项目，请先在项目管理中新建项目并添加达人。" />}
    {'error' in result && <Alert type="error" showIcon message={result.error} action={<Button onClick={retry}>重试</Button>} />}
    {projectId && names && (!names.length || stale) && <Alert type="warning" showIcon
      message={!names.length ? '当前项目暂无达人，请先在项目管理中添加。' : '原达人或收款人已不在项目内，请重新选择。'}
      action={<Button onClick={retry}>刷新达人</Button>} />}
    <Form.Item name="projectId" label="项目名称" rules={[{ required: true, message: '请选择项目' }]}>
      <Select showSearch optionFilterProp="label" placeholder="请选择项目" options={projects.map(p => ({ value: p.id, label: p.name }))} />
    </Form.Item>
    <Form.Item name="creatorName" label="达人名称" rules={selectMember('达人')}>
      <Select showSearch loading={!!projectId && result.loading} disabled={unavailable} placeholder={prompt} options={people}
        popupRender={memberMenu} />
    </Form.Item>
    <Form.Item name="payeeName" label={<>收款人<small>仅限本项目达人，默认同名</small></>} rules={selectMember('收款人')}>
      <Select showSearch options={people} popupRender={memberMenu} disabled={unavailable || !creator} placeholder="请选择收款人" />
    </Form.Item>
    <Form.Item name="country" label="达人国家"><Input placeholder="国家 / 地区" maxLength={100} /></Form.Item>
    <Form.Item name="amount" label="付款金额" rules={[...required, {
      validator: async (_, value) => {
        if (value && !(Number(value) > 0)) throw new Error('请输入大于零的付款金额');
      },
    }]}>
      <InputNumber stringMode controls={false} precision={2}
        formatter={(value, info) => info.userTyping ? info.input : value ? formatAmount(String(value)) : ''}
        placeholder="输入大于 0 的金额" />
    </Form.Item>
    <Form.Item name="currency" label="付款币种" rules={required}>
      <Select showSearch options={options(currencies)} placeholder="选择币种" />
    </Form.Item>
    <Form.Item name="method" label="付款方式" rules={required}>
      <Select {...methodMenu} options={options(methods)} placeholder="选择付款方式" />
    </Form.Item>
    <Form.Item name="urgent" label="加急 / 正常">
      <Select options={[{ value: false, label: '正常' }, { value: true, label: '加急' }]} />
    </Form.Item>
    <Form.Item name="cooperationDate" label="合作日期" {...dayField}
      extra={detail?.cooperationMonth
        ? '原合作月份 ' + detail.cooperationMonth + (previous && !cooperationDate ? '' : '（仅保留在处理记录中）')
        : undefined}>
      <BeijingDatePicker format="YYYY-MM-DD" placeholder="选择日期" onKeyDown={confirmDate} onOpenChange={onCalendarChange} />
    </Form.Item>
    <Form.Item name="cooperationCompletedDate" label="合作完成日期" {...dayField} dependencies={['cooperationDate']}
      rules={[({ getFieldValue }) => ({ validator: async (_, end) => {
        const start = getFieldValue('cooperationDate');
        if (start && end && end < start) throw new Error('合作完成日期不能早于合作日期');
      } })]}>
      <BeijingDatePicker format="YYYY-MM-DD" placeholder="选择日期" onKeyDown={confirmDate} onOpenChange={onCalendarChange} />
    </Form.Item>
    <Form.Item name="payeeInfo" label="收款信息" className={styles.wide}
      rules={[{ required: true, whitespace: true, message: '请填写收款信息' }]}>
      <Input.TextArea autoSize={{ minRows: 2, maxRows: 5 }} maxLength={2000} placeholder="填写收款账号或银行资料" />
    </Form.Item>
    <Form.Item name="remark" label="备注" className={styles.wide}>
      <Input.TextArea autoSize={{ minRows: 1, maxRows: 4 }} maxLength={1000} placeholder="选填补充信息" />
    </Form.Item>
    <Form.Item name="attachment" label="达人合作截图" className={styles.wide}
      rules={[{ required: true, message: '请上传达人合作截图后再提交' }]}>
      <CooperationScreenshot disabled={disabled} />
    </Form.Item>
  </Form>;
}
