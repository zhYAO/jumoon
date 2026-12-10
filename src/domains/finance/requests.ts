import { message } from 'antd';
import { apiRequest, isApiError } from '@/shared/api/client';

export const states = { pending: '待审核', approved: '待付款', returned: '待补充', withdrawn: '已撤回', paid: '已付款' };
export const methods = ['Bank', 'PayPal', 'Wise', 'Zelle'];
export const currencies = ['USD', 'CNY', 'EUR', 'GBP', 'JPY', 'HKD', 'SGD', 'AUD', 'CAD'];
type PaymentState = keyof typeof states;
export type ProjectOption = { id: number; name: string };
export type View = 'mine' | 'queue' | 'all';
export type Filters = { view: View; includeProjects?: boolean; projectId?: number; method?: string; state?: PaymentState; keyword?: string; pageNo: number };
export type Attachment = { name: string; content: string };
export type PaymentFilePurpose = 'cooperation' | 'receipt';
export type PaymentFields = {
  projectId: number; creatorName: string; amount: string; currency: string; method: string; payeeInfo: string;
  country?: string; urgent?: boolean; cooperationMonth?: string; remark?: string; attachment?: Attachment;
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
export type ActionBody = { action: Action; version: number; reason?: string; payment?: PaymentFields; paidAt?: string; receipt?: Attachment };
const path = '/admin-api/finance/requests';
export const requests = {
  page: (params: Filters) => apiRequest<{ list: RequestRow[]; total: number; projects?: ProjectOption[] | null }>(path + '/page', { params, skipErrorToast: true }),
  detail: (id: number) => apiRequest<RequestDetail>(path + '/' + id, { skipErrorToast: true }),
  create: (data: PaymentFields, requestId: string) => apiRequest<number>(path + '/create', { method: 'POST', data: { ...data, requestId }, timeout: 0, skipErrorToast: true }),
  act: (id: number, data: ActionBody, requestId: string) => apiRequest<number>(path + '/' + id + '/action', { method: 'PUT', data: { ...data, requestId }, timeout: 0, skipErrorToast: true }),
  file: (id: number, purpose: PaymentFilePurpose) => apiRequest<Attachment & { type: string }>(path + '/' + id + '/file/' + purpose, { timeout: 0 }),
};

export function readFile(file: File): Promise<Attachment> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({ name: file.name, content: String(reader.result).split(',')[1] });
    reader.onerror = () => reject(new Error('文件读取失败，请重新选择'));
    reader.readAsDataURL(file);
  });
}
export function saveFile(file: Attachment & { type: string }) {
  const parts: BlobPart[] = [];
  // Decode on Base64 boundaries to avoid expanding the entire file into a JS string and array.
  const blockSize = 64 * 1024;
  for (let offset = 0; offset < file.content.length; offset += blockSize) {
    const block = atob(file.content.slice(offset, offset + blockSize));
    const bytes = new Uint8Array(block.length);
    for (let i = 0; i < block.length; i++) bytes[i] = block.charCodeAt(i);
    parts.push(bytes);
  }
  const url = URL.createObjectURL(new Blob(parts, { type: file.type }));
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
