import { history, useAccess, useLocation } from '@umijs/max';
import { ConfigProvider, Tabs } from 'antd';
import { lazy, Suspense, useState } from 'react';
import type { View } from '@/domains/finance/requests';
import { PageLayout } from '@/shared/components/PageLayout';
import { listButtonConfig, listPageTheme } from '@/shared/theme';
import PaidPayments from './PaidPayments';
import RequestList from './RequestList';
import styles from './index.less';

const ExistingPayment = lazy(() => import('./PaymentDialog').then(module => ({ default:module.ExistingPayment })));
const labels = { mine:'我的申请',queue:'待处理',paid:'已付款',all:'全部记录' };

export default function PaymentsWorkspace() {
  const access = useAccess();
  const location = useLocation();
  const [paidDetail,setPaidDetail] = useState<number>();
  const params = new URLSearchParams(location.search);
  const keys: (View|'paid')[] = [];
  if (access.canRequestPayment) keys.push('mine');
  if (access.canReviewPayment) keys.push('queue');
  keys.push('paid');
  if (access.canReviewPayment || !access.canRequestPayment) keys.splice(1, 0, 'all');
  const requested = params.get('view') || (params.has('projectId') ? 'paid' : '');
  const view = keys.find(k => k === requested) || keys[0];
  return <ConfigProvider button={listButtonConfig} theme={listPageTheme}>
    <PageLayout as="main" className={`${styles.page} ${styles.workspace}`} title="付款管理">
      <Tabs animated={false} activeKey={view} items={keys.map(key => ({ key,label:labels[key] }))}
        onChange={key => history.replace({ pathname:location.pathname,search:'view=' + key })} />
      {view === 'paid' ? <PaidPayments open={setPaidDetail} /> : <RequestList key={view} view={view} />}
      {paidDetail != null && <Suspense fallback={null}><ExistingPayment mode="detail" id={paidDetail} projects={[]} close={() => setPaidDetail(undefined)} saved={() => setPaidDetail(undefined)} /></Suspense>}
    </PageLayout></ConfigProvider>;
}
