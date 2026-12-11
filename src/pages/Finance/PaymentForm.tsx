import { Alert, Col, Form, Input, InputNumber, Row, Select, message } from 'antd';
import { currencies, methods, type PaymentFields, type ProjectOption, type RequestDetail } from '@/domains/finance/requests';

const required = [{ required: true, message: '请填写此项' }];
export function AttachmentField({ value, onChange }: { value?: File; onChange?: (file?: File) => void }) {
  return <input type="file" aria-label="添加附件" accept=".png,.jpg,.jpeg,.pdf" title={value?.name}
    onChange={event => {
      const file = event.target.files?.[0];
      if (file && file.size > 25 * 1024 * 1024) {
        message.error('文件不能超过 25 MiB');
        event.target.value = '';
        onChange?.(undefined);
      } else onChange?.(file);
    }} />;
}
export type FormFields = Omit<PaymentFields, 'attachment'> & { attachment?: File };

export default function PaymentForm({ projects, detail, submit, disabled }: {
  projects: ProjectOption[]; detail?: RequestDetail; submit: (values: FormFields) => void; disabled: boolean;
}) {
  const reason = detail?.state === 'returned' ? detail.history.filter(event => event.action === '退回补充').at(-1) : undefined;
  const options = (values: string[]) => values.map(value => ({ value, label: value }));
  return <Form<FormFields> id="payment-form" layout="vertical" disabled={disabled} onFinish={submit}
    initialValues={detail ? { ...detail, payeeInfo: detail.payeeInfo ?? '' } : { urgent: false }}>
    <Alert showIcon type="info" message={reason ? '退回原因 · ' + reason.note : '已创建的项目可用于关联付款和财务统计。'} />
    <Form.Item name="projectId" label="项目名称" rules={required}><Select showSearch optionFilterProp="label"
      placeholder="选择一个项目" options={projects.map(p => ({ value: p.id, label: p.name }))} /></Form.Item>
    <Row gutter={16}><Col span={12}><Form.Item name="creatorName" label="红人支付（收款人）" rules={[...required,{ whitespace:true }]}>
      <Input placeholder="输入达人或收款人名称" maxLength={160} /></Form.Item></Col>
      <Col span={12}><Form.Item name="country" label="红人国家"><Input placeholder="国家 / 地区" maxLength={100} /></Form.Item></Col></Row>
    <Row gutter={16}><Col span={12}><Form.Item name="amount" label="付款金额" rules={required}>
      <InputNumber stringMode precision={2} min="0.01" style={{ width:'100%' }} placeholder="输入大于 0 的金额" /></Form.Item></Col>
      <Col span={12}><Form.Item name="currency" label="付款币种" rules={required}><Select options={options(currencies)} placeholder="选择币种" /></Form.Item></Col></Row>
    <Row gutter={16}><Col span={12}><Form.Item name="method" label="付款方式" rules={required}><Select options={options(methods)} placeholder="选择付款方式" /></Form.Item></Col>
      <Col span={12}><Form.Item name="urgent" label="加急 / 正常"><Select options={[{ value:false,label:'正常' },{ value:true,label:'加急' }]} /></Form.Item></Col></Row>
    <Form.Item name="cooperationMonth" label="合作月份 / 完成月份"><Input type="month" /></Form.Item>
    <Form.Item name="payeeInfo" label="红人付款信息" rules={[...required,{ whitespace:true }]}><Input.TextArea maxLength={2000} placeholder="填写收款账号或银行资料" /></Form.Item>
    <Form.Item name="remark" label="备注"><Input.TextArea maxLength={1000} placeholder="选填补充信息" /></Form.Item>
    <Form.Item name="attachment" label="达人合作截图" extra={detail?.files.find(f => f.purpose === 'cooperation')?.name || '可选 · PNG、JPG 或 PDF'}>
      <AttachmentField /></Form.Item>
  </Form>;
}
