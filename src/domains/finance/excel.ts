import { apiRequest } from '@/shared/api/client';
import type { Selection } from './queries';
import type { Attachment, Filters } from './requests';

export type ExportFilters = Omit<Partial<Filters>, 'view' | 'projectId'> & Selection & { view: 'mine' | 'queue' | 'paid' | 'all'; paidOn?: string };
export type ExcelRow = { sheet:string; row:number; number:string; applicant:string; state:string; paidAt:string;
  outcome:'error'|'skip'|'paid'|'pending'; reason:string };
type Workbook = Attachment & { type:string };
const url = '/admin-api/finance/excel/';
export const paymentExcel = {
  template: () => apiRequest<Workbook>(url+'template', { timeout: 0 }),
  export: (params: ExportFilters) => apiRequest<Workbook>(url+'export',{ params,timeout:0,skipErrorToast:true }),
  preview: (data: Attachment) => apiRequest<ExcelRow[]>(url+'preview',{ method:'POST',data,timeout:0,skipErrorToast:true }),
  confirm: (data: Attachment,rows:number[]) => apiRequest<ExcelRow[]>(url+'confirm',{ method:'POST',data:{ ...data,rows },timeout:0,skipErrorToast:true }),
};
