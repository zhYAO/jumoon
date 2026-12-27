import { Select } from 'antd';
import { LocalPage } from '@/shared/components/ListPagination/LocalPage';
import type { MappingKey, MappingOptions, Mappings, unmatchedNames } from '@/domains/finance/excel';
import { TableText } from '@/shared/components/TableText';
import styles from './index.less';

export type MappingSource = { names: ReturnType<typeof unmatchedNames>; options: MappingOptions };
type Props = MappingSource & {
  mapping: Mappings;
  setMapping: (value: Mappings) => void;
  disabled: boolean;
};

function MatchGroup({ group, names, options, mapping, setMapping, disabled }: Props & { group: MappingKey }) {
  if (!names[group].size) return null;
  const entries = Array.from(names[group]);
  const source = group === 'projects' ? '项目' : '发起人';
  const target = group === 'projects' ? '项目' : '员工';
  const title = source + '匹配';
  const change = (name: string, id?: number) => {
    const updated = { ...mapping[group], [name]: id };
    if (id === undefined) delete updated[name];
    setMapping({ ...mapping, [group]: updated });
  };
  return <section aria-label={title} className={styles.mappingGroup}>
    <header>
      <h3>{title}</h3>
      <span>已匹配 {Object.keys(mapping[group]).length} / {entries.length}</span>
    </header>
    <LocalPage className={styles.mappingScroll} rows={entries} label={title + '列表'} disabled={disabled}>{page => <>
      <div className={styles.mappingRow}><span>表中{source}</span><span>影响行数</span><span>系统{target}</span></div>
      {page.map(([name, count]) =>
        <div className={styles.mappingRow} key={name}>
          <TableText>{name}</TableText><span>{count} 行</span>
          <Select aria-label={source + '「' + name + '」对应的' + target}
            disabled={disabled} allowClear showSearch optionFilterProp="label"
            options={options[group]} placeholder={'选择已有' + target}
            value={Object.hasOwn(mapping[group], name) ? mapping[group][name] : undefined}
            onChange={value => change(name, value)} />
        </div>)}
    </>}</LocalPage>
  </section>;
}

export function PaymentMappings(props: Props) {
  return <>
    <p>每个名称只需选择一次。成功导入后会记住你的选择，下次自动填入，可随时修改。未匹配的行将保留在问题列表中。</p>
    <MatchGroup {...props} group="projects" />
    <MatchGroup {...props} group="employees" />
  </>;
}
