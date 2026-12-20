import { Alert, Checkbox, Select } from 'antd';
import { setBatchAdd, type CreatorChoices, type CreatorGroup, type CreatorOptions } from '@/domains/finance/excel';
import { TableText } from '@/shared/components/TableText';
import { LocalPage } from '@/shared/components/ListPagination/LocalPage';
import styles from './index.less';

export type CreatorSource = { groups: CreatorGroup[]; options: CreatorOptions };
type Props = CreatorSource & {
  choices: CreatorChoices;
  onChange: (choices: CreatorChoices) => void;
  disabled: boolean;
};

export function CreatorMappings({ groups, options, choices, onChange, disabled }: Props) {
  const { canAdd, projects } = options;
  const remaining = groups.filter(({ key }) => !choices[key]).length;
  const adding = groups.filter(({ key }) => choices[key] === 'add').length;
  const placeholder = groups.some(group => /^达人\s*id$/i.test(group.source) && group.count > 1);
  function choose(key: string, value?: number | 'add') {
    const updated = { ...choices };
    if (value === undefined) delete updated[key];
    else updated[key] = value;
    onChange(updated);
  }
  return <>
    <p>每个项目单独匹配，同一项目内的同名达人只选一次。成功导入后会记住你的匹配。未匹配的行不会导入。</p>
    {placeholder && <Alert type="warning" showIcon message="多行的达人名称都是「达人id」，同一项目会按一位达人处理。如涉及多人，请先补全原表 D 列。" />}
    <section aria-label="达人匹配" className={styles.mappingGroup}>
      <header>
        <h3>项目达人</h3>
        <span>已匹配 {groups.length - remaining - adding} · 待加入 {adding} · 未匹配 {remaining}</span>
      </header>
      {canAdd ? <div className={styles.batchAdd}>
        <Checkbox checked={adding > 0 && !remaining} indeterminate={adding > 0 && remaining > 0}
          disabled={disabled || !remaining && !adding}
          onChange={event => onChange(setBatchAdd(groups, choices, event.target.checked))}>
          批量按原名加入（{remaining + adding}）
        </Checkbox>
        <span>仅处理各页未匹配的达人，确认导入时生效</span>
      </div> : <p className={styles.matchHint}>仅可选择项目内已有达人。如需添加，请联系有项目维护权限的同事。</p>}
      <LocalPage className={styles.mappingScroll} rows={groups} label="项目达人匹配" disabled={disabled}>
        {page => <>
          <div className={styles.creatorRow}>
            <span>所属项目</span><span>表中达人</span><span>影响行数</span><span>项目内达人</span>
            {canAdd && <span>加入项目</span>}
          </div>
          {page.map(({ key, projectId, project, source, count }) => {
            const value = choices[key];
            const members = projects[projectId] ?? [];
            const add = value === 'add';
            const label = '「' + project + '」的「' + source + '」';
            return <div key={key} className={styles.creatorRow}>
              <TableText>{project}</TableText>
              <TableText>{source}</TableText>
              <span>{count} 行</span>
              <Select aria-label={label + '对应的项目达人'} options={members} showSearch
                allowClear optionFilterProp="label" disabled={disabled || add || !members.length}
                placeholder={add ? source : members.length ? '选择已有达人' : '暂无项目达人'}
                value={add ? undefined : value} onChange={id => choose(key, id)} />
              {canAdd && <Checkbox aria-label={'将' + label + '按原名加入项目'} disabled={disabled}
                checked={add} onChange={event => choose(key, event.target.checked ? 'add' : undefined)}>
                按原名加入
              </Checkbox>}
            </div>;
          })}
        </>}
      </LocalPage>
    </section>
  </>;
}
