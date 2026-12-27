import { apiRequest } from '@/shared/api/client';

export const states = { pending: '待审核', approved: '待付款', returned: '待补充', withdrawn: '已撤回', paid: '已付款' };
export const methods = ['Bank', 'PayPal', 'Wise', 'Zelle', '万里汇', '支付宝'];
export const currencies = ['USD', 'CNY', 'EUR', 'GBP', 'JPY', 'HKD', 'SGD', 'AUD', 'CAD', 'MYR', 'VND', 'THB', 'MXN'];
type PaymentState = keyof typeof states;
export type ProjectOption = { id: number; name: string };
export type View = 'mine' | 'queue' | 'all';
export type Filters = { view: View; projectId?: number; method?: string; state?: PaymentState; keyword?: string; pageNo: number; pageSize: number };
export type Attachment = { name: string; content: string };
export type DownloadFile = File | (Attachment & { type: string });
export type PaymentFilePurpose = 'cooperation' | 'receipt';
export type Cooperation = {
  creatorName: string;
  payeeName: string;
  cooperationDate?: string | null;
  cooperationCompletedDate?: string | null;
};
export type PaymentFields = Cooperation & {
  projectId: number; amount: string; currency: string; method: string; payeeInfo: string;
  country?: string; urgent?: boolean; remark?: string; attachment?: Attachment;
};
export type RequestRow = Cooperation & {
  canDelete: boolean;
  id: number; applicationNo: string; projectId: number; project: string; applicantId: number; applicant: string;
  amount: string; currency: string; method: string; state: PaymentState; version: number;
  createdAt: string | null; resubmittedAt?: string | null;
};
export type PaymentSnapshot = Omit<PaymentFields, 'projectId' | 'payeeInfo' | 'attachment'> & {
  project: string; month: string;
};
export type RequestDetail = RequestRow & {
  country: string; urgent: boolean; cooperationMonth: string; remark: string; paidAt: string | null; payeeInfo: string | null;
  files: { purpose: PaymentFilePurpose; name: string; type: string }[];
  history: { action: string; note: string; actor: string; createdAt: string; snapshot: (PaymentSnapshot & { previous?: PaymentSnapshot }) | null }[];
};
export type Action = 'withdraw' | 'resubmit' | 'return' | 'approve' | 'pay';
export type ActionBody = { action: Action; version: number; reason?: string; payment?: PaymentFields; paidAt?: string; receipt?: Attachment };
const path = '/admin-api/finance/requests';
export const requests = {
  projectCreators: (projectId: number) => apiRequest<string[]>(path + '/project-creators', { params: { projectId }, skipErrorToast: true }),
  page: (params: Filters) => apiRequest<{ list: RequestRow[]; total: number; projects: ProjectOption[] }>(path + '/page', { params, skipErrorToast: true }),
  remove: (id: number, version: number) => apiRequest<boolean>(path + '/' + id, {
    method: 'DELETE', params: { version }, skipErrorToast: true,
  }),
  detail: (id: number) => apiRequest<RequestDetail>(path + '/' + id, { skipErrorToast: true }),
  create: (data: PaymentFields, requestId: string) => apiRequest<number>(path + '/create', { method: 'POST', data: { ...data, requestId }, timeout: 0, skipErrorToast: true }),
  act: (id: number, data: ActionBody, requestId: string) => apiRequest<number>(path + '/' + id + '/action', { method: 'PUT', data: { ...data, requestId }, timeout: 0, skipErrorToast: true }),
  file: (id: number, purpose: PaymentFilePurpose) => apiRequest<DownloadFile>(
    path + '/' + id + '/file/' + purpose, { download: true, timeout: 0, skipErrorToast: true },
  ),
};

export function readFile(file: File): Promise<Attachment> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve({ name: file.name, content: String(reader.result).split(',')[1] });
    reader.onerror = () => reject(new Error('文件读取失败，请重新选择'));
    reader.readAsDataURL(file);
  });
}
export function fileBlob(file: DownloadFile) {
  if (file instanceof Blob) return file;
  const parts: BlobPart[] = [];
  // Decode on Base64 boundaries to avoid expanding the entire file into a JS string and array.
  const blockSize = 64 * 1024;
  for (let offset = 0; offset < file.content.length; offset += blockSize) {
    const block = atob(file.content.slice(offset, offset + blockSize));
    const bytes = new Uint8Array(block.length);
    for (let i = 0; i < block.length; i++) bytes[i] = block.charCodeAt(i);
    parts.push(bytes);
  }
  return new Blob(parts, { type: file.type });
}

export function saveFile(file: DownloadFile) {
  const url = URL.createObjectURL(fileBlob(file));
  const link = document.createElement('a');
  link.href = url;
  link.download = file.name;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 30000);
}
