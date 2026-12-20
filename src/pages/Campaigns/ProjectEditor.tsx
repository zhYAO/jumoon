import { CloseOutlined, InfoCircleOutlined, SearchOutlined } from '@ant-design/icons';
import { Alert, Button, Form, Input, Modal, message, type InputRef } from 'antd';
import { useEffect, useRef, useState } from 'react';
import { projectService, type CreatorMatch, type Project } from '@/domains/projects/service';
import { useDialogFocus } from '@/shared/hooks/useDialogFocus';
import styles from './projects.less';

type Props = {
  project?: Project;
  close: () => void;
  saved: (id: number, hasCreators: boolean) => void;
};

type Selection = { name: string; match?: CreatorMatch | null };

export function ProjectEditor({ project, close, saved }: Props) {
  useDialogFocus();
  const [requestId] = useState(() => crypto.randomUUID());
  const [name, setName] = useState('');
  const [input, setInput] = useState('');
  const [selected, setSelected] = useState<Selection[]>([]);
  const [result, setResult] = useState<{ query: string; matches: CreatorMatch[] }>();
  const [warning, setWarning] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const submitting = useRef(false);
  const creatorInput = useRef<InputRef>(null);
  const draft = input.trim().normalize();
  const matches = result?.query === draft ? result.matches : undefined;
  const existing = project?.creators.map(member => member.name) ?? [];
  const duplicate = (value: string) => existing.includes(value) ? '已在本项目'
    : selected.some(item => item.name === value) ? '本次已添加' : '';
  const duplicateHint = duplicate(draft);
  const shared = selected.findLast(item => item.match?.projects.length);

  useEffect(() => {
    if (!draft) return;
    let active = true;
    const timer = window.setTimeout(() => {
      projectService.findCreators(draft).then(items => {
        if (active) setResult({ query: draft, matches: items });
      }).catch(() => {
        if (active) setWarning('暂时无法查询已有达人，保存时仍会自动复用同名达人。');
      });
    }, 180);
    return () => { active = false; window.clearTimeout(timer); };
  }, [draft]);

  function add(value: string) {
    if (!value || duplicate(value) || busy) return;
    const entry: Selection = { name: value, match: matches ? matches.find(item => item.name === value) ?? null : undefined };
    setSelected(items => [...items, entry]);
    // 快速回车可能早于联想查询返回。只更新这次加入的标签，避免覆盖已移除后重新加入的同名项。
    if (entry.match === undefined) {
      projectService.findCreators(value).then(items => {
        const match = items.find(item => item.name === value) ?? null;
        setSelected(current => current.map(item => item === entry ? { name: value, match } : item));
      }).catch(() => setWarning('保存时将自动复用同名达人。'));
    }
    setInput('');
    setError('');
    creatorInput.current?.focus();
  }

  async function submit() {
    if (submitting.current || (!project && !name.trim())) return;
    const names = selected.map(item => item.name);
    if (draft && !duplicateHint) names.push(draft);
    if (project && !names.length) return;
    submitting.current = true;
    setBusy(true);
    setError('');
    try {
      if (project) {
        const added = await projectService.addCreators(project.id, names);
        message.success(added ? '已添加 ' + added + ' 位达人' : '所选达人已在本项目中');
        saved(project.id, true);
      } else {
        const id = await projectService.create(name.trim(), requestId, names);
        message.success('项目创建成功' + (names.length ? '，已添加 ' + names.length + ' 位达人' : ''));
        saved(id, names.length > 0);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : '保存失败，请重试');
    } finally {
      submitting.current = false;
      setBusy(false);
    }
  }

  return <Modal open centered width={600} title={project ? '添加达人' : '新建项目'} className={'jumoon-dialog ' + styles.editor}
    okText={project ? '确认添加' : '创建项目'} cancelText="取消" onCancel={close} onOk={submit} confirmLoading={busy}
    okButtonProps={{ disabled: project ? !selected.length && (!draft || !!duplicateHint) : !name.trim() }}
    closable={!busy} keyboard={!busy} maskClosable={!busy} cancelButtonProps={{ disabled: busy }}>
    <Form layout="vertical" disabled={busy} onFinish={submit}>
      {project ? <div className={styles.summary}><strong>{project.name}</strong><span>{project.code}</span></div>
        : <Form.Item required label="项目名称" htmlFor="project-name" help={name && !name.trim() ? '请输入项目名称' : undefined}
          validateStatus={name && !name.trim() ? 'error' : undefined}>
          <Input id="project-name" maxLength={160} placeholder="请输入项目名称" value={name} onChange={e => setName(e.target.value)} autoFocus />
        </Form.Item>}
      <Form.Item label="达人名称" required={!!project} htmlFor="creator-name" className={styles.creatorField}>
        <span className={styles.hint}>{project ? '可一次添加多位' : '选填，可稍后添加'}</span>
        <Input ref={creatorInput} id="creator-name" autoFocus={!!project} maxLength={160} value={input}
          onChange={e => { setInput(e.target.value); setWarning(''); }}
          onPressEnter={e => {
            if (e.nativeEvent.isComposing) return;
            e.preventDefault();
            add(draft);
          }} allowClear suffix={<SearchOutlined />} placeholder="输入达人名称，按回车添加" />
      </Form.Item>
      <div className={styles.suggestions} aria-live="polite">
        {duplicateHint ? <span><strong>{draft}</strong>{duplicateHint}</span>
          : draft ? <Button type="text" onClick={() => add(draft)}><strong>{draft}</strong>
            {matches?.some(item => item.name === draft) ? '复用已有达人' : matches ? '添加新达人' : '添加'}</Button>
            : <div><InfoCircleOutlined /> 同名达人将直接复用，不会重复创建。</div>}
        {matches?.filter(item => item.name !== draft).map(item =>
          <Button type="text" key={item.name} disabled={!!duplicate(item.name)} onClick={() => add(item.name)}>
            <strong>{item.name}</strong>{duplicate(item.name) || '复用已有达人'}
          </Button>)}
      </div>
      <strong>本次添加（{selected.length}）</strong>
      <div className={styles.chips}>
        {selected.map(item => <span key={item.name}>
          <b>{item.name}</b><small>{item.match ? '复用' : item.match === null ? '新建' : ''}</small>
          <Button type="text" aria-label={'移除 ' + item.name} icon={<CloseOutlined />}
            onClick={() => setSelected(items => items.filter(other => other !== item))} />
        </span>)}
      </div>
      {shared?.match && <div className={styles.note}>{shared.name} 已关联 {shared.match.projects.join('、')}，可同时加入本项目。</div>}
      {warning && <div className={styles.note}>{warning}</div>}
      {error && <Alert showIcon type="error" message={error} />}
    </Form>
  </Modal>;
}
