import { useDialogFocus } from '@/shared/hooks/useDialogFocus';
import { Alert, Button, Descriptions, Modal, Space, Table } from 'antd';
import { useRef, useState } from 'react';
import { paymentExcel, type ExcelRow, type ExportFilters } from '@/domains/finance/excel';
import modal from '@/domains/iam/components/UserFormModal/index.less';
import styles from './index.less';
import { readFile, saveFile, states, type Attachment } from '@/domains/finance/requests';

type Props = { mode:'import'|'export'; filters:ExportFilters; project?:string; close:()=>void; saved?:()=>void };
const accepted = (r: ExcelRow) => r.outcome === 'paid' || r.outcome === 'pending';
export default function PaymentExcelDialog({ mode,filters,project,close,saved }: Props) {
  useDialogFocus();
  const [file,setFile] = useState<Attachment>();
  const [rows,setRows] = useState<ExcelRow[]>();
  const [done,setDone] = useState(false);
  const [busy,setBusy] = useState(false);
  const [error,setError] = useState('');
  const lock = useRef(false);
  async function run(action:()=>Promise<void>) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setError('');
    try { await action(); } catch (e) { setError(e instanceof Error ? e.message : '操作失败，请重试'); }
    finally { lock.current = false; setBusy(false); }
  }
  const exporting = mode === 'export';
  const title = exporting ? '导出付款明细表' : done ? '导入结果' : rows ? '预览并校验' : '导入付款明细表';
  const eligible = rows?.filter(accepted) || [];
  return <Modal open centered className={[modal.create, done && styles.importResult].filter(Boolean).join(' ')}
    styles={{ mask:{ background:'rgba(27,33,68,.4)' } }} width={rows ? 920 : 764} title={title} onCancel={close} closable={!busy} keyboard={!busy} maskClosable={!busy}
    footer={<Space>{!done && <Button disabled={busy} onClick={rows ? () => { setRows(undefined);setError(''); } : close}>{rows ? '返回上传' : '取消'}</Button>}
      {exporting ? <Button type="primary" loading={busy} onClick={() => run(async () => { saveFile(await paymentExcel.export(filters));close(); })}>导出付款明细表</Button>
      : done ? <Button type="primary" onClick={close}>完成</Button> : rows ?
        <Button type="primary" disabled={!eligible.length} loading={busy} onClick={() => run(async () => {
          if (!file) return;setRows(await paymentExcel.confirm(file,eligible.map(r => r.row)));setDone(true);saved?.();
        })}>确认导入</Button> :
        <Button type="primary" disabled={!file} loading={busy} onClick={() => run(async () => { if(file) setRows(await paymentExcel.preview(file)); })}>预览并校验</Button>}</Space>}>
    {error && <Alert type="error" showIcon message={error} />}
    {exporting ? <Descriptions title="当前导出范围" items={[
      { key:'project',label:'项目',children:project || '全部项目' },
      { key:'currency',label:'币种',children:filters.currency || '全部币种' },
      { key:'state',label:'状态',children:filters.view === 'paid' ? '已付款' : filters.state ? states[filters.state] : filters.view === 'queue' ? '全部待办' : '全部状态' },
      ...(filters.method ? [{ key:'method',label:'付款方式',children:filters.method.split(',').join('、') }] : []),
      ...(filters.keyword ? [{ key:'keyword',label:'搜索',children:filters.keyword }] : []),
      ...(filters.paidOn ? [{ key:'date',label:'完成日期',children:filters.paidOn }] : []),
    ]} /> : !rows ? <Space direction="vertical"><strong>选择付款明细表</strong><p>支持 .xlsx，可选择模板或之前导出的付款明细表。</p>
      {file && <span>{file.name}</span>}
      <input type="file" accept=".xlsx" aria-label="选择付款明细表" disabled={busy} onChange={e => {
        const selection = e.target.files?.[0];setFile(undefined);
        if (selection) void run(async () => {
          if (!selection.name.toLowerCase().endsWith('.xlsx') || selection.size>5*1024*1024) throw new Error('请选择 5 MiB 以内的 .xlsx 付款明细表');
          setFile(await readFile(selection));
        });
      }} /><Button type="link" disabled={busy} onClick={() => run(async () => saveFile(await paymentExcel.template()))}>下载付款明细表模板</Button>
      <p>待审核行进入财务待办。已付款行须填写付款完成时间，并计入项目支出。重复编号会跳过。</p></Space> :
      <><p>{file?.name} · 工作表「{rows[0]?.sheet || '付款明细表'}」 · {rows.length} 行记录</p>
        {done && <dl className={styles.importCounts}>
          {[['新增',eligible.length],['跳过',rows.filter(r => r.outcome === 'skip').length],['失败',rows.filter(r => r.outcome === 'error').length]].map(([label,count]) =>
            <div key={label}><dt>{label}</dt><dd>{count} 行</dd></div>)}
        </dl>}
        <Alert showIcon type={done ? 'success' : 'info'} message={(done ? '新增 ' : '可导入 ') + eligible.length + ' 行（待审核 ' +
          rows.filter(r => r.outcome === 'pending').length + ' 行、已付款 ' + rows.filter(r => r.outcome === 'paid').length +
          ' 行），跳过 ' + rows.filter(r => r.outcome === 'skip').length + ' 行，失败 ' + rows.filter(r => r.outcome === 'error').length + ' 行。'} />
        <h3>{done ? '付款明细表问题行' : '逐行校验'}</h3>
        <Table<ExcelRow> rowKey="row" size="small" dataSource={done ? rows.filter(r => !accepted(r)) : rows} pagination={{ pageSize:10,showSizeChanger:false,hideOnSinglePage:true }}
          locale={{ emptyText:done ? '没有问题行' : '工作表没有付款记录' }} columns={done ? [
            { title:'原表行',dataIndex:'row' },{ title:'申请编号',dataIndex:'number' },{ title:'原因',dataIndex:'reason' },
            { title:'处理结果',render:(_,r) => r.outcome === 'skip' ? '跳过，保留原记录' : '未写入，修正后重试' },
          ] : [
            { title:'原表行',dataIndex:'row' },{ title:'申请编号',dataIndex:'number' },{ title:'发起人',dataIndex:'applicant' },
            { title:'付款状态',dataIndex:'state' },{ title:'付款完成时间',dataIndex:'paidAt' },{ title:'校验结果与去向',render:(_,r) =>
              ({ error:'失败',skip:'跳过',paid:'可导入',pending:'可导入' }[r.outcome] + ' · ' + r.reason) },
          ]} /></>}
  </Modal>;
}
