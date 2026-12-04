import { apiRequest } from '@/shared/api/client';

export type Selection = { projectId?: number; currency?: string };
export type PaidQuery = Selection & { keyword?: string; method?: string; paidOn?: string; pageNo?: number };
export type Catalog = {
  projects: { id: number; name: string }[];
  currencies: string[];
  projectId: number | null;
  currency: string | null;
};
type AmountGroup = { name: string; amount: string };
export type Summary = Catalog & { total: string; count: number; months: AmountGroup[]; methods: AmountGroup[] };
export type Payment = {
  id: number; requestId: number | null; hasReceipt: boolean; applicationNo: string; creatorName: string; applicant: string; method: string; amount: string; paidAt: string;
};
export type PaidPage = Catalog & { methods: string[]; list: Payment[]; total: number };

export const financeQueries = {
  summary: (params: Selection) => apiRequest<Summary>('/admin-api/finance/summary', { params, skipErrorToast: true }),
  payments: (params: PaidQuery) => apiRequest<PaidPage>('/admin-api/finance/paid-page', { params, skipErrorToast: true }),
};
