import { history, useAccess, useLocation } from '@umijs/max';
import { Tabs } from 'antd';
import { Suspense, useState } from 'react';
import type { View } from '@/domains/finance/requests';
import { PageLayout } from '@/shared/components/PageLayout';
import PaidPayments from './PaidPayments';
import RequestList from './RequestList';
import { ExistingPayment } from './dialogs';
import styles from './index.less';

const labels = { mine: '我的申请', queue: '待处理', paid: '已付款', all: '全部记录' };

export default function PaymentsWorkspace() {
  const access = useAccess();
  const location = useLocation();
  const [paidDetail, setPaidDetail] = useState<number>();
  const params = new URLSearchParams(location.search);
  const keys: (View | 'paid')[] = [];
  if (access.canRequestPayment) keys.push('mine');
  if (access.canReviewPayment) keys.push('queue');
  keys.push('paid');
  keys.splice(1, 0, 'all');
  const requested = params.get('view') || (params.has('projectId') ? 'paid' : '');
  const view = keys.find(k => k === requested) || keys[0];
  // Links in the exported workbook go through the regular authenticated detail view.
  const linked = view === 'all' ? Number(params.get('paymentId')) : 0;
  const detailId = Number.isSafeInteger(linked) && linked > 0 ? linked : paidDetail;
  const close = () => {
    setPaidDetail(undefined);
    if (params.has('paymentId')) {
      params.delete('paymentId');
      history.replace({ pathname: location.pathname, search: params.toString() });
    }
  };
  return <PageLayout className={`${styles.page} ${styles.workspace}`} title="付款管理">
    <Tabs animated={false} activeKey={view} items={keys.map(key => ({ key, label: labels[key] }))}
      onChange={key => history.replace({ pathname: location.pathname, search: 'view=' + key })} />
    {view === 'paid' ? <PaidPayments open={setPaidDetail} /> : <RequestList key={view} view={view} />}
    {detailId != null && <Suspense fallback={null}>
      <ExistingPayment mode="detail" id={detailId} projects={[]} close={close} saved={close} />
    </Suspense>}
  </PageLayout>;
}
