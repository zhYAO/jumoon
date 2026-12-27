import { apiRequest } from '@/shared/api/client';
import { subtotal } from './dashboard';
import type { Selection } from './queries';
import type { Attachment, DownloadFile, Filters, RequestRow } from './requests';

export type ExportFilters = Omit<Partial<Filters>, 'view' | 'projectId'> & Selection & { view: 'mine' | 'queue' | 'paid' | 'all'; paidOn?: string };
type Match = {
  unmatchedProject?: string; unmatchedApplicant?: string;
  suggestedProject?: number; suggestedApplicant?: number;
  projectId?: number; unmatchedCreator?: string; suggestedCreator?: number;
  project?: string; count?: number;
};
export type ExcelRow = Match & {
  sheet: string; row: number; applicant: string; creatorName: string; project: string; state: string; paidAt: string;
  amount?: string; currency?: string;
  originalCreator?: string; willAddCreator?: boolean;
  outcome: 'error' | 'skip' | RequestRow['state']; reason: string;
};
export type MappingKey = 'projects' | 'employees';
export type Mappings = Record<MappingKey, Record<string, number>>;
export type MappingOptions = Record<MappingKey, { value: number; label: string }[]>;
export type CreatorOptions = { canAdd: boolean; projects: Record<number, MappingOptions['projects']> };
export type CreatorGroup = {
  key: string; projectId: number; project: string; source: string; count: number; suggested?: number;
};
export type CreatorChoices = Partial<Record<string, number | 'add'>>;
type CreatorChoice = Pick<CreatorGroup, 'source' | 'projectId'> & { target: number | 'add' };

function creatorKey(projectId: number, name: string) {
  return projectId + ':' + name;
}

export function unmatchedCreators(rows: Match[]): CreatorGroup[] {
  const groups = new Map<string, CreatorGroup>();
  for (const { projectId, project, unmatchedCreator: source, suggestedCreator, count = 1 } of rows) {
    if (!projectId || !project || !source) continue;
    const key = creatorKey(projectId, source);
    const entry = groups.get(key);
    if (entry) entry.count += count;
    else groups.set(key, { key, projectId, project, source, count, suggested: suggestedCreator });
  }
  return [...groups.values()];
}

export function previousCreators(groups: CreatorGroup[], options: CreatorOptions, current: CreatorChoices = {}): CreatorChoices {
  const choices: CreatorChoices = {};
  const active = new Map<number, Set<number>>();
  for (const { key, projectId, suggested } of groups) {
    const target = current[key] ?? suggested;
    if (target === 'add' && options.canAdd) choices[key] = 'add';
    if (typeof target !== 'number') continue;
    if (!active.has(projectId)) active.set(projectId, new Set(options.projects[projectId]?.map(member => member.value)));
    if (active.get(projectId)?.has(target)) choices[key] = target;
  }
  return choices;
}

export function creatorChoices(groups: CreatorGroup[], choices: CreatorChoices): CreatorChoice[] {
  const selected: CreatorChoice[] = [];
  for (const { key, projectId, source } of groups) {
    const target = choices[key];
    if (target !== undefined) selected.push({ projectId, source, target });
  }
  return selected;
}

export function setBatchAdd(groups: CreatorGroup[], choices: CreatorChoices, checked: boolean) {
  const updated = { ...choices };
  for (const { key } of groups) {
    if (checked && !updated[key]) updated[key] = 'add';
    if (!checked && updated[key] === 'add') delete updated[key];
  }
  return updated;
}

export function unmatchedNames(rows: Match[]) {
  const names = { projects: new Map<string, number>(), employees: new Map<string, number>() };
  for (const { unmatchedProject, unmatchedApplicant, count = 1 } of rows) {
    if (unmatchedProject) names.projects.set(unmatchedProject, (names.projects.get(unmatchedProject) ?? 0) + count);
    if (unmatchedApplicant) names.employees.set(unmatchedApplicant, (names.employees.get(unmatchedApplicant) ?? 0) + count);
  }
  return names;
}

export function previousMatches(rows: Match[], options: MappingOptions): Mappings {
  const projects = new Set(options.projects.map(p => p.value));
  const employees = new Set(options.employees.map(p => p.value));
  const choices = { projects: new Map<string, number>(), employees: new Map<string, number>() };
  for (const { unmatchedProject, unmatchedApplicant, suggestedProject, suggestedApplicant } of rows) {
    if (unmatchedProject && suggestedProject && projects.has(suggestedProject)) choices.projects.set(unmatchedProject, suggestedProject);
    if (unmatchedApplicant && suggestedApplicant && employees.has(suggestedApplicant)) choices.employees.set(unmatchedApplicant, suggestedApplicant);
  }
  return { projects: Object.fromEntries(choices.projects), employees: Object.fromEntries(choices.employees) };
}

export function classifyRows(rows: ExcelRow[]) {
  const eligible: number[] = [];
  const problems: ExcelRow[] = [];
  const additions = new Set<string>();
  const counts = { paid: 0, approved: 0, pending: 0, returned: 0, withdrawn: 0, skip: 0, error: 0 };
  const paid = new Map<string, { amount: string }[]>();
  for (const item of rows) {
    counts[item.outcome] += 1;
    if (item.outcome === 'error' || item.outcome === 'skip') problems.push(item);
    else {
      eligible.push(item.row);
      if (item.willAddCreator && item.projectId) additions.add(creatorKey(item.projectId, item.creatorName));
    }
    if (item.outcome === 'paid' && item.currency && item.amount) {
      const group = paid.get(item.currency) ?? [];
      group.push({ amount: item.amount });
      paid.set(item.currency, group);
    }
  }
  const totals = Array.from(paid, ([currency, group]) => ({ currency, amount: subtotal(group), count: group.length }));
  return { eligible, problems, counts, totals, creatorCount: additions.size };
}

const url = '/admin-api/finance/excel/';
export const paymentExcel = {
  template: () => apiRequest<DownloadFile>(url+'template', { download: true, timeout: 0 }),
  export: ({ pageNo, pageSize, ...params }: ExportFilters) => apiRequest<DownloadFile>(url+'export', { params, download: true, timeout: 0, skipErrorToast: true }),
  options: () => apiRequest<MappingOptions>(url+'mapping-options', { skipErrorToast:true }),
  creatorOptions: (projectIds: number[]) => apiRequest<CreatorOptions>(url+'creator-options', {
    method: 'POST', data: projectIds, skipErrorToast: true,
  }),
  preview: (file: Attachment, mapping: Mappings, creators: CreatorChoice[] = [], step: 'names' | 'creators' | 'rows' = 'rows') =>
    apiRequest<ExcelRow[] | { matches: Match[] }>(url+'preview', {
      method: 'POST', params: { step }, data: { ...file, ...mapping, creators }, timeout: 0, skipErrorToast: true,
    }),
  confirm: (file: Attachment, rows: number[], mapping: Mappings, creators: CreatorChoice[]) =>
    apiRequest<ExcelRow[]>(url+'confirm',{ method:'POST',data:{ ...file,...mapping,creators,rows },timeout:0,skipErrorToast:true }),
};
