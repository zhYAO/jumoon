import { Alert, Button, Select, Space, Spin } from 'antd';
import { history, useLocation } from '@umijs/max';
import { useEffect, useState, type ReactNode } from 'react';
import { paidKeywordMaxLength, type Catalog, type PaidQuery } from '@/domains/finance/queries';
import { isApiError, isAbortError } from '@/shared/api/client';
import styles from './index.less';

export function useFinanceQuery<T extends Catalog>(read: (params: PaidQuery, signal: AbortSignal) => Promise<T>, view?: 'paid') {
  const location = useLocation();
  const [attempt, setAttempt] = useState(0);
  const key = location.pathname + location.search + '#' + attempt;
  const [result, setResult] = useState<{ key: string; data?: T; lastData?: T; error?: { message: string; code?: number } }>();
  const params = new URLSearchParams(location.search);
  useEffect(() => {
    const controller = new AbortController();
    const filters = Object.fromEntries(new URLSearchParams(location.search));
    read(filters, controller.signal).then(data => {
      if (!controller.signal.aborted) setResult({ key, data, lastData: data });
    }).catch((err: unknown) => {
      if (isAbortError(err)) return;
      const error = { message: err instanceof Error ? err.message : '查询失败', code: isApiError(err) ? err.code : undefined };
      if (!controller.signal.aborted) setResult(previous => ({ key, error, lastData: previous?.lastData }));
    });
    return () => controller.abort();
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
  const invalidKeyword = view === 'paid' && Array.from(params.get('keyword') || '').length > paidKeywordMaxLength;
  const invalidSelection = current?.error?.code === 404 && params.has('currency');
  const hasFilters = Array.from(params.keys()).some(name => name !== 'view');
  const errorFeedback = current?.error ? <Alert type="error" showIcon
      message={invalidKeyword ? `搜索关键词最多 ${paidKeywordMaxLength} 个字符` : current.error.message}
      action={<Space wrap>
        <Button onClick={() => setAttempt(v => v + 1)}>重试</Button>
        {invalidKeyword && <Button onClick={() => change({ keyword: null })}>清除搜索</Button>}
        {invalidSelection && <Button onClick={() => change({ currency: null })}>清除币种</Button>}
        {hasFilters && <Button onClick={() => change({ view: view ?? params.get('view') }, true)}>重置筛选</Button>}
      </Space>} /> : undefined;
  return {
    data: current?.data,
    filterData: current?.data ?? (current?.error ? current.lastData : undefined),
    params, change, loading: !current, errorFeedback,
    feedback: errorFeedback ?? <Spin aria-label="正在加载" />,
  };
}

const currencyNames = new Intl.DisplayNames(['zh-CN'], { type: 'currency' });

export function ProjectFilters({ catalog, change, children, alwaysVisible = false }: {
  catalog?: Catalog; change: (values: Record<string, string | number | null>, reset?: boolean) => void;
  children?: ReactNode; alwaysVisible?: boolean;
}) {
  if (!catalog && !alwaysVisible) return null;
  const projects = [{ value: 'all' as const, label: '所有项目' }, ...(catalog?.projects.map(p => ({ value: p.id, label: p.name })) ?? [])];
  const currencies = [{ value: 'all', label: '所有币种' }, ...(catalog?.currencies.map(value => ({ value, label: value + ' · ' + currencyNames.of(value) })) ?? [])];
  return <section className={`jumoon-card ${styles.filters}`} aria-label="查询条件">
    <label>项目<Select aria-label="项目" value={catalog?.projectId} placeholder={catalog ? '暂无可访问项目' : '请选择项目'}
      disabled={!catalog?.projects.length} options={projects}
      onChange={projectId => change({ projectId, currency: projectId === 'all' || catalog?.currency === 'all' ? catalog?.currency ?? null : null }, true)} /></label>
    <label>币种<Select aria-label="币种" value={catalog?.currency} placeholder={catalog ? '暂无币种' : '请选择币种'}
      disabled={!catalog?.currencies.length} options={currencies}
      onChange={currency => change({ projectId: catalog?.projectId ?? null, currency }, true)} /></label>
    {children}<Button onClick={() => change({}, true)}>重置</Button>
  </section>;
}
