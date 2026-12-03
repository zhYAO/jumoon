import { Alert, Button, Select, Spin } from 'antd';
import { history, useLocation } from '@umijs/max';
import { useEffect, useState, type ReactNode } from 'react';
import type { Catalog, PaidQuery } from '@/domains/finance/queries';
import styles from './index.less';

export function useFinanceQuery<T>(read: (params: PaidQuery) => Promise<T>) {
  const location = useLocation();
  const [attempt, setAttempt] = useState(0);
  const key = location.pathname + location.search + '#' + attempt;
  const [result, setResult] = useState<{ key: string; data?: T; error?: string }>();
  const params = new URLSearchParams(location.search);
  useEffect(() => {
    let active = true;
    const filters = Object.fromEntries(new URLSearchParams(location.search));
    read(filters).then(data => {
      if (active) setResult({ key, data });
    }).catch((err: Error) => {
      if (active) setResult({ key, error: err.message || '查询失败' });
    });
    return () => { active = false; };
  }, [key, location.search, read]);

  function change(values: Record<string, string | number | null>, reset = false) {
    const next = reset ? new URLSearchParams() : new URLSearchParams(location.search);
    next.delete('pageNo');
    Object.entries(values).forEach(([name, value]) => {
      if (value == null || value === '') next.delete(name);
      else next.set(name, String(value));
    });
    history.replace({ pathname: location.pathname, search: next.toString() });
  }
  const current = result?.key === key ? result : undefined;
  return { data: current?.data, params, change, feedback: current?.error
    ? <Alert type="error" showIcon message={current.error} action={<Button onClick={() => setAttempt(v => v + 1)}>重试</Button>} />
    : <Spin aria-label="正在加载" /> };
}

const currencyNames = new Intl.DisplayNames(['zh-CN'], { type: 'currency' });

export function ProjectFilters({ catalog, change, children }: {
  catalog: Catalog; change: (values: Record<string, string | number | null>, reset?: boolean) => void; children?: ReactNode;
}) {
  return <section className={styles.filters} aria-label="查询条件">
    <label>项目<Select aria-label="项目" value={catalog.projectId} placeholder="暂无可访问项目"
      disabled={!catalog.projects.length} options={catalog.projects.map(p => ({ value: p.id, label: p.name }))}
      onChange={projectId => change({ projectId }, true)} /></label>
    <label>币种<Select aria-label="币种" value={catalog.currency} placeholder="暂无币种"
      disabled={!catalog.currencies.length} options={catalog.currencies.map(value => ({ value, label: value + ' · ' + currencyNames.of(value) }))}
      onChange={currency => change({ projectId: catalog.projectId, currency }, true)} /></label>
    {children}<Button onClick={() => change({}, true)}>重置</Button>
  </section>;
}
