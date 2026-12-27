import { useDialogFocus } from '@/shared/hooks/useDialogFocus';
import { Alert, Button, Descriptions, Modal, Segmented, Space, Spin, Table } from 'antd';
import { useMemo, useRef, useState } from 'react';
import {
  classifyRows, creatorChoices, paymentExcel, previousCreators, previousMatches, unmatchedCreators, unmatchedNames,
  type CreatorChoices, type ExcelRow, type ExportFilters, type Mappings,
} from '@/domains/finance/excel';
import { formatAmount } from '@/domains/finance/paymentDraft';
import { TableText } from '@/shared/components/TableText';
import { PaymentMappings, type MappingSource } from './PaymentMappings';
import { CreatorMappings, type CreatorSource } from './CreatorMappings';
import { LocalPage } from '@/shared/components/ListPagination/LocalPage';
import styles from './index.less';
import { readFile, saveFile, states, type Attachment } from '@/domains/finance/requests';

type Props = { mode:'import'|'export'; filters:ExportFilters; project?:string; close:()=>void; saved?:()=>void };
export default function PaymentExcelDialog({ mode,filters,project,close,saved }: Props) {
  useDialogFocus();
  const [file,setFile] = useState<Attachment>();
  const [rows,setRows] = useState<ExcelRow[]>();
  const [source, setSource] = useState<MappingSource>();
  const [mapping, setMapping] = useState<Mappings>({ projects: {}, employees: {} });
  const [matching, setMatching] = useState<'names' | 'creators'>();
  const [creatorSource, setCreatorSource] = useState<CreatorSource>();
  const [choices, setChoices] = useState<CreatorChoices>({});
  const creators = creatorChoices(creatorSource?.groups ?? [], choices);
  const [previewFilter, setPreviewFilter] = useState<'all' | 'error' | 'skip'>('all');
  const [done,setDone] = useState(false);
  const [activity,setActivity] = useState('');
  const busy = Boolean(activity);
  const [error,setError] = useState('');
  const lock = useRef(false);
  async function run(label:string, action:()=>Promise<void>) {
    if (lock.current) return;
    lock.current = true; setActivity(label); setError('');
    try { await action(); } catch (e) { setError(e instanceof Error ? e.message : '操作失败，请重试'); }
    finally { lock.current = false; setActivity(''); }
  }
  const exporting = mode === 'export';
  const title = exporting ? '导出付款明细表' : done ? '导入结果'
    : matching === 'names' ? '匹配项目和发起人' : matching === 'creators' ? '匹配项目达人'
    : rows ? '预览并校验' : '导入付款明细表';
  const { counts, eligible, problems, totals, creatorCount } = useMemo(() => classifyRows(rows ?? []), [rows]);
  const displayed = done ? problems : previewFilter === 'all' ? rows : problems.filter(r => r.outcome === previewFilter);
  const summary = (Object.keys(states) as (keyof typeof states)[])
    .filter(key => counts[key]).map(key => states[key] + ' ' + counts[key] + ' 行').join('、');
  async function preview() {
    if (!file) return;
    const step = !matching ? 'names' : matching === 'names' ? 'creators' : 'rows';
    const response = await paymentExcel.preview(file, mapping, matching === 'creators' ? creators : [], step);
    const result = Array.isArray(response) ? response : response.matches;
    const names = unmatchedNames(result);
    const groups = unmatchedCreators(result);
    if (!matching && (names.projects.size || names.employees.size)) {
      const options = await paymentExcel.options();
      setSource({ names, options });
      setMapping(previousMatches(result, options));
      setMatching('names');
    } else if (matching !== 'creators' && groups.length) {
      const options = await paymentExcel.creatorOptions([...new Set(groups.map(g => g.projectId))]);
      setCreatorSource({ groups, options });
      setChoices(previousCreators(groups, options, choices));
      setMatching('creators');
    } else {
      if (matching !== 'creators') {
        setCreatorSource(undefined);
        setChoices({});
      }
      setMatching(undefined);
    }
    setRows(Array.isArray(response) ? response : []);
    setPreviewFilter('all');
  }
  function back() {
    setRows(undefined); setSource(undefined); setMatching(undefined); setError('');
    setCreatorSource(undefined); setChoices({});
    setMapping({ projects: {}, employees: {} });
  }
  function changeNames(next: Mappings) {
    // 仅改发起人时保留本次选择。项目改变时需要重新核对成员和加入意向。
    if (next.projects !== mapping.projects) {
      setCreatorSource(undefined);
      setChoices({});
    }
    setMapping(next);
  }
  return <Modal open centered className={`jumoon-dialog ${rows ? styles.importDialog : ''} ${done ? styles.importResult : ''}`}
    width={rows ? (matching || done ? 990 : 1100) : 764} title={title} onCancel={close} closable={!busy} keyboard={!busy} maskClosable={!busy}
    footer={<Space wrap>{!done && <Button disabled={busy} onClick={rows ? back : close}>{rows ? '返回上传' : '取消'}</Button>}
      {source && matching !== 'names' && !done &&
        <Button disabled={busy} onClick={() => { setMatching('names'); setError(''); }}>修改项目和发起人</Button>}
      {creatorSource && !matching && !done &&
        <Button disabled={busy} onClick={() => { setMatching('creators'); setError(''); }}>修改达人匹配</Button>}
      {exporting ? <Button type="primary" disabled={busy} onClick={() => run('正在导出付款明细表…', async () => { saveFile(await paymentExcel.export(filters));close(); })}>导出付款明细表</Button>
      : done ? <Button type="primary" onClick={close}>完成</Button> : rows && !matching ?
        <Button type="primary" disabled={!eligible.length || busy} onClick={() => run('正在上传并导入…', async () => {
          if (!file) return;
          setRows(await paymentExcel.confirm(file,eligible,mapping,creators));
          setDone(true);
          saved?.();
        })}>{eligible.length ? `确认导入 ${eligible.length} 行` : '无可导入记录'}</Button> :
        <Button type="primary" disabled={!file || busy} onClick={() => run('正在上传并校验…', preview)}>{matching ? '重新校验' : '预览并校验'}</Button>}</Space>}>
    {activity && <div role="status"><Space><Spin size="small" />{activity}</Space></div>}
    {error && <Alert type="error" showIcon message={error} />}
    {exporting && <p>仅导出当前筛选条件下有导出权限的记录，数量可能少于列表。</p>}
    {exporting ? <Descriptions title="当前导出范围" items={[
      { key:'project',label:'项目',children:project || '全部项目' },
      { key:'currency',label:'币种',children:filters.currency && filters.currency !== 'all' ? filters.currency : '所有币种' },
      { key:'state',label:'状态',children:filters.view === 'paid' ? '已付款' : filters.state ? states[filters.state] : filters.view === 'queue' ? '全部待办' : '全部状态' },
      ...(filters.method ? [{ key:'method',label:'付款方式',children:filters.method.split(',').join('、') }] : []),
      ...(filters.keyword ? [{ key:'keyword',label:'搜索',children:filters.keyword }] : []),
      ...(filters.paidOn ? [{ key:'date',label:'完成日期',children:filters.paidOn }] : []),
    ]} /> : !rows ? <Space direction="vertical"><strong>选择付款明细表</strong><p>支持 .xlsx「数据表」及旧版付款明细表。先匹配项目和发起人，再按项目匹配达人。</p>
      {file && <span>{file.name}</span>}
      <input type="file" accept=".xlsx" aria-label="选择付款明细表" disabled={busy} onChange={e => {
        const selection = e.target.files?.[0];setFile(undefined);
        if (selection) void run('正在读取文件…', async () => {
          if (!selection.name.toLowerCase().endsWith('.xlsx')) throw new Error('请选择 .xlsx 付款明细表');
          setFile(await readFile(selection));
        });
      }} /><Button type="link" disabled={busy} onClick={() => run('正在下载模板…', async () => saveFile(await paymentExcel.template()))}>下载付款明细表模板</Button>
      <p>「已通过」须有完成时间，导入后计入已付支出。「审批中」和「待付款」进入财务待办。重复记录会跳过，外部截图链接不会下载。</p></Space> :
      matching === 'names' && source ? <PaymentMappings {...source} mapping={mapping} setMapping={changeNames} disabled={busy} /> :
      matching === 'creators' && creatorSource ? <CreatorMappings {...creatorSource} choices={choices} onChange={setChoices} disabled={busy} /> :
      <><p>{file?.name} · 工作表「{rows[0]?.sheet || '数据表'}」 · {rows.length} 行记录</p>
        {done && <dl className={styles.importCounts}>
          {[['新增',eligible.length],['跳过',counts.skip],['失败',counts.error]].map(([label,count]) =>
            <div key={label}><dt>{label}</dt><dd>{count} 行</dd></div>)}
        </dl>}
        <Alert showIcon type={counts.error ? 'warning' : done ? 'success' : 'info'}
          message={`${done ? '新增' : '可导入'} ${eligible.length} 行，跳过 ${counts.skip} 行，失败 ${counts.error} 行。` +
            (creatorCount ? `${done ? '已新增' : '确认后将新增'} ${creatorCount} 个项目达人关联。` : '')}
          description={summary || undefined} />
        {totals.length > 0 && <section className={styles.importAmounts} aria-label="已付入账金额">
          <strong>{done ? '本次计入支出' : '确认后计入支出'}</strong>
          {totals.map(({ currency, amount, count }) => <span key={currency}>
            {currency} {formatAmount(amount)} <small>· {count} 笔</small>
          </span>)}
        </section>}
        {done ? <h3>付款明细表问题行</h3> : <div className={styles.previewHeading}>
          <h3>逐行校验</h3>
          {problems.length > 0 && <Segmented aria-label="筛选校验结果" value={previewFilter} onChange={setPreviewFilter}
            options={[
              { label: `全部 ${rows.length}`, value: 'all' as const },
              { label: `待修正 ${counts.error}`, value: 'error' as const, disabled: !counts.error },
              { label: `跳过 ${counts.skip}`, value: 'skip' as const, disabled: !counts.skip },
            ]} />}
        </div>}
        <LocalPage className={styles.importTable} label={done ? '问题行' : '逐行校验'} disabled={busy}
          filter={done ? 'result' : previewFilter} rows={displayed ?? []}>{page =>
        <Table<ExcelRow> rowKey="row" size="small" dataSource={page} pagination={false}
          locale={{ emptyText:done ? '没有问题行' : '工作表没有付款记录' }} columns={done ? [
            { title:'原表行',dataIndex:'row' },
            { title:'达人',dataIndex:'creatorName',render:value => <TableText>{value || '—'}</TableText> },
            { title:'原因',dataIndex:'reason',render:value => <TableText className={styles.reason}>{value}</TableText> },
            { title:'处理结果',render:(_,r) => r.outcome === 'skip' ? '跳过，保留原记录' : '未写入，修正后重试' },
          ] : [
            { title:'原表行',dataIndex:'row' },
            { title:'项目名称',dataIndex:'project',render:value => <TableText className={styles.applicant}>{value || '—'}</TableText> },
            { title:'达人',dataIndex:'creatorName',render:(value, r) =>
              <TableText className={styles.creatorName}
                fullText={r.originalCreator ? `表中「${r.originalCreator}」匹配为「${value}」` : undefined}>
                {r.willAddCreator ? '加入项目 · ' + value : value || '—'}
              </TableText> },
            { title:'发起人',dataIndex:'applicant',render:value => <TableText className={styles.applicant}>{value}</TableText> },
            { title:'付款金额',align:'right',render:(_,r) => r.amount ? `${r.currency} ${formatAmount(r.amount)}` : '—' },
            { title:'原表状态',dataIndex:'state',render:value => <TableText>{value || '—'}</TableText> },
            { title:'完成时间',dataIndex:'paidAt',render:value => <TableText>{value || '—'}</TableText> },
            { title:'校验结果与去向',render:(_,r) =>
              <TableText className={styles.destination}>
                {(r.outcome === 'error' ? '失败' : r.outcome === 'skip' ? '跳过' : states[r.outcome]) + ' · ' + r.reason}
              </TableText> },
          ]} />
        }</LocalPage></>}
  </Modal>;
}
