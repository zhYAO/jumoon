import { apiRequest } from '@/shared/api/client';

export const paidKeywordMaxLength = 128;

type ProjectSelection = number | 'all';
export type Selection = { projectId?: ProjectSelection; currency?: string };
export type PaidQuery = Selection & { keyword?: string; method?: string; paidOn?: string; pageNo?: number };
export type Catalog = {
  projects: { id: number; name: string }[];
  currencies: string[];
  projectId: ProjectSelection | null;
  currency: string | null;
};
type AmountGroup = { name: string; amount: string };
type CurrencySummary = { currency: string; total: string; count: number; months: AmountGroup[]; methods: AmountGroup[] };
export type Summary = Catalog & Omit<CurrencySummary, 'currency'> & { byCurrency: CurrencySummary[] };
export type Payment = {
  id: number; requestId: number | null; hasReceipt: boolean; applicationNo: string; projectId: number; creatorName: string;
  applicant: string; method: string; currency: string; amount: string; paidAt: string;
};
type PaidPage = Catalog & { methods: string[]; list: Payment[]; total: number };

export const financeQueries = {
  summary: (params: Selection, signal?: AbortSignal) => apiRequest<Summary>('/admin-api/finance/summary', { signal, params, skipErrorToast: true }),
  payments: (params: PaidQuery, signal?: AbortSignal) => apiRequest<PaidPage>('/admin-api/finance/paid-page', { signal, params, skipErrorToast: true }),
};
