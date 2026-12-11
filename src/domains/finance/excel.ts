import { apiBlobRequest, apiRequest } from '@/shared/api/client';
import type { Selection } from './queries';
import type { Filters } from './requests';

export type ExportFilters = Omit<Partial<Filters>, 'view' | 'projectId'> & Selection & { view: 'mine' | 'queue' | 'paid' | 'all'; paidOn?: string };
export type ExcelRow = { sheet:string; row:number; number:string; applicant:string; state:string; paidAt:string;
  outcome:'error'|'skip'|'paid'|'pending'; reason:string };
type Preview = { rows: ExcelRow[]; fileSha256: string; attributionChecksum: string };
const url = '/admin-api/finance/excel/';
export const paymentExcel = {
  template: () => apiBlobRequest(url+'template'),
  export: (params: ExportFilters) => apiBlobRequest(url+'export', { params, skipErrorToast:true }),
  preview: (file: File) => {
    const data = new FormData();
    data.set('file', file);
    return apiRequest<Preview>(url+'preview', { method:'POST', data, timeout:0, skipErrorToast:true });
  },
  confirm: (file: File, rows: number[], fileSha256: string, attributionChecksum: string) => {
    const data = new FormData();
    data.set('file', file);
    data.set('rows', JSON.stringify(rows));
    data.set('fileSha256', fileSha256);
    data.set('attributionChecksum', attributionChecksum);
    return apiRequest<ExcelRow[]>(url+'confirm', { method:'POST', data, timeout:0, skipErrorToast:true });
  },
};
