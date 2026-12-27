import { apiRequest } from '@/shared/api/client';
import type { Cooperation } from './requests';

export const paidKeywordMaxLength = 128;

type ProjectSelection = number | 'all';
export type Selection = { projectId?: ProjectSelection; currency?: string };
export type PaidQuery = Selection & { keyword?: string; method?: string; paidOn?: string; pageNo?: number; pageSize?: number };
export type Catalog = {
  projects: { id: number; name: string }[];
  currencies: string[];
  projectId: ProjectSelection | null;
  currency: string | null;
};
type AmountGroup = { name: string; amount: string };
export type CurrencySummary = { currency: string; total: string; count: number; months: AmountGroup[]; methods: (AmountGroup & { count: number })[] };
export type Summary = Catalog & Omit<CurrencySummary, 'currency'> & { byCurrency: CurrencySummary[] };
export type Payment = Cooperation & {
  canDelete: boolean; version: number | null;
  id: number; requestId: number | null; hasReceipt: boolean; applicationNo: string; projectId: number;
  applicant: string; method: string; currency: string; amount: string; paidAt: string;
};
type PaidPage = Catalog & { methods: string[]; list: Payment[]; total: number };

export const financeQueries = {
  summary: (params: Selection) => apiRequest<Summary>('/admin-api/finance/summary', { params, skipErrorToast: true }),
  payments: (params: PaidQuery) => apiRequest<PaidPage>('/admin-api/finance/paid-page', { params, skipErrorToast: true }),
};
