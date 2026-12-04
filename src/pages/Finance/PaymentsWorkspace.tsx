import { history, useAccess, useLocation } from '@umijs/max';
import { ConfigProvider, Spin, Tabs } from 'antd';
import { lazy, Suspense, useState } from 'react';
import type { View } from '@/domains/finance/requests';
import PaidPayments from './PaidPayments';
import styles from './index.less';

const RequestList = lazy(() => import('./RequestList'));
const ExistingPayment = lazy(() => import('./PaymentDialog').then(module => ({ default:module.ExistingPayment })));
const labels = { mine:'我的申请',queue:'待处理',paid:'已付款',all:'全部记录' };
const paymentTheme = { token:{ colorPrimary:'#1b2144',colorBorder:'#dde2eb',borderRadius:6,fontFamily:'inherit' } };

export default function PaymentsWorkspace() {
  const access = useAccess();
  const location = useLocation();
  const [paidDetail,setPaidDetail] = useState<number>();
  const params = new URLSearchParams(location.search);
  const keys: (View|'paid')[] = [];
  if (access.canRequestPayment) keys.push('mine');
  if (access.canReviewPayment) keys.push('queue');
  keys.push('paid');
  if (access.canReviewPayment || !access.canRequestPayment) keys.push('all');
  const requested = params.get('view') || (params.has('projectId') ? 'paid' : '');
  const view = keys.find(k => k === requested) || keys[0];
  return <ConfigProvider button={{ autoInsertSpace:false }} theme={view === 'paid' ? undefined : paymentTheme}>
    <main className={styles.page + ' ' + styles.workspace} style={{ position:'relative' }}><h1>付款管理</h1>
      <p>{view === 'mine' ? '提交关联项目的付款申请，查看本人发起的记录。' : view === 'queue' ? '处理待审核和待付款申请。' : view === 'paid' ? '按项目核对付款完成时间与付款凭证。' : '在同一列表查看角色数据范围内的付款记录。'}</p>
      <Tabs activeKey={view} items={keys.map(key => ({ key,label:labels[key] }))}
        onChange={key => history.replace({ pathname:location.pathname,search:'view=' + key })} />
      {view === 'paid' ? <PaidPayments open={setPaidDetail} /> : <Suspense fallback={<Spin />}><RequestList key={view} view={view} /></Suspense>}
      <Suspense fallback={<Spin />}>{paidDetail != null && <ExistingPayment mode="detail" id={paidDetail} projects={[]} close={() => setPaidDetail(undefined)} saved={() => setPaidDetail(undefined)} />}</Suspense>
    </main></ConfigProvider>;
}
