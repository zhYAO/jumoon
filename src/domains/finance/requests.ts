import { message } from 'antd';
import { apiBlobRequest, apiRequest, isApiError } from '@/shared/api/client';

export const states = { pending: '待审核', approved: '待付款', returned: '待补充', withdrawn: '已撤回', paid: '已付款' };
export const methods = ['Bank', 'PayPal', 'Wise', 'Zelle'];
export const currencies = ['USD', 'CNY', 'EUR', 'GBP', 'JPY', 'HKD', 'SGD', 'AUD', 'CAD'];
type PaymentState = keyof typeof states;
export type ProjectOption = { id: number; name: string };
export type View = 'mine' | 'queue' | 'all';
export type Filters = { view: View; includeProjects?: boolean; projectId?: number; method?: string; state?: PaymentState; keyword?: string; pageNo: number };
export type PaymentFilePurpose = 'cooperation' | 'receipt';
export type PaymentFields = {
  projectId: number; creatorName: string; amount: string; currency: string; method: string; payeeInfo: string;
  country?: string; urgent?: boolean; cooperationMonth?: string; remark?: string; attachment?: File;
};
export type RequestRow = {
  id: number; applicationNo: string; projectId: number; project: string; applicantId: number; applicant: string;
  creatorName: string; amount: string; currency: string; method: string; state: PaymentState; version: number; createdAt: string | null;
};
export type RequestDetail = RequestRow & {
  country: string; urgent: boolean; cooperationMonth: string; remark: string; paidAt: string | null; payeeInfo: string | null;
  files: { purpose: PaymentFilePurpose; name: string }[];
  history: { action: string; note: string; actor: string; createdAt: string; snapshot: (Omit<PaymentFields,'projectId'|'payeeInfo'> & { project: string; month: string }) | null }[];
};
export type Action = 'withdraw' | 'resubmit' | 'return' | 'approve' | 'pay';
export type ActionBody = { action: Action; version: number; reason?: string; payment?: PaymentFields; paidAt?: string; receipt?: File };
const path = '/admin-api/finance/requests';
export const requests = {
  page: (params: Filters, signal?: AbortSignal) => apiRequest<{ list: RequestRow[]; total: number; projects?: ProjectOption[] | null }>(path + '/page', { signal, params, skipErrorToast: true }),
  detail: (id: number, signal?: AbortSignal) => apiRequest<RequestDetail>(path + '/' + id, { signal, skipErrorToast: true }),
  create: ({ attachment, ...fields }: PaymentFields, requestId: string) => {
    const data = new FormData();
    data.set('payload', JSON.stringify({ ...fields, requestId }));
    if (attachment) data.set('attachment', attachment);
    return apiRequest<number>(path + '/create', { method: 'POST', data, timeout: 0, skipErrorToast: true });
  },
  act: (id: number, { payment, receipt, ...action }: ActionBody, requestId: string) => {
    const data = new FormData();
    const { attachment, ...fields } = payment || {};
    data.set('payload', JSON.stringify({ ...action, payment: payment && fields, requestId }));
    if (attachment) data.set('attachment', attachment);
    if (receipt) data.set('receipt', receipt);
    return apiRequest<number>(path + '/' + id + '/action', { method: 'PUT', data, timeout: 0, skipErrorToast: true });
  },
  file: (id: number, purpose: PaymentFilePurpose) => apiBlobRequest(path + '/' + id + '/file/' + purpose),
};

export function saveFile(file: { blob: Blob; name: string }) {
  const url = URL.createObjectURL(file.blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = file.name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 30000);
}

export async function downloadPaymentFile(id: number, purpose: PaymentFilePurpose) {
  const hideLoading = message.loading('正在下载附件…', 0);
  try {
    saveFile(await requests.file(id, purpose));
  } catch (error) {
    // API failures already display a message or redirect an expired session.
    if (!isApiError(error)) message.error('附件下载失败，请重试');
  } finally {
    hideLoading();
  }
}
