import { describe, expect, it, vi } from 'vitest';
import {
  classifyRows, creatorChoices, paymentExcel, previousCreators, previousMatches,
  setBatchAdd, unmatchedCreators, unmatchedNames, type ExcelRow,
} from '@/domains/finance/excel';
import { apiRequest } from '@/shared/api/client';

vi.mock('@/shared/api/client', () => ({ apiRequest: vi.fn() }));

const row: ExcelRow = {
  sheet: '数据表', row: 2, applicant: '表中发起人', creatorName: '历史达人', project: '原项目',
  state: '已通过', paidAt: '2026-01-05 09:30:00', outcome: 'paid', reason: '', currency: 'USD', amount: '10.12',
};

describe('付款导入预览', () => {
  it('旧弹窗仍能按原参数传达人映射并获得逐行预览，新弹窗按步骤请求', () => {
    const file = { name: '明细.xlsx', content: 'test' };
    const mapping = { projects: { 旧项目: 8 }, employees: {} };
    const creators = [{ projectId: 8, source: '达人', target: 9 }];
    paymentExcel.preview(file, mapping, creators);
    expect(vi.mocked(apiRequest).mock.calls.at(-1)?.[1]).toMatchObject({
      params: { step: 'rows' }, data: { ...file, ...mapping, creators },
    });
    for (const step of ['names', 'creators'] as const) {
      paymentExcel.preview(file, mapping, [], step);
      expect(vi.mocked(apiRequest).mock.calls.at(-1)?.[1]).toMatchObject({
        params: { step }, data: { ...file, ...mapping, creators: [] },
      });
    }
  });

  it('分组响应和逐行响应的影响行数与上次选择一致', () => {
    const rows = Array.from({ length: 1372 }, () => ({
      ...row, unmatchedProject: '旧名称', suggestedProject: 3, unmatchedApplicant: '员工',
    }));
    const groups = [{ unmatchedProject: '旧名称', suggestedProject: 3, count: rows.length },
      { unmatchedApplicant: '员工', count: rows.length }];
    const options = { projects: [{ value: 3, label: '新项目' }], employees: [] };
    expect(unmatchedNames(groups)).toEqual(unmatchedNames(rows));
    expect(previousMatches(groups, options)).toEqual(previousMatches(rows, options));
    const creator = { project: '新项目', projectId: 3, unmatchedCreator: '原达人', suggestedCreator: 7 };
    expect(unmatchedCreators([{ ...creator, count: rows.length }]))
      .toEqual(unmatchedCreators(rows.map(r => ({ ...r, ...creator }))));
  });

  it('在各自的目标项目中合并原名，按项目检查历史匹配，批量添加保留人工选择', () => {
    const a = { ...row, projectId: 15, unmatchedCreator: '原名', suggestedCreator: 13 };
    const b = { ...a, projectId: 16, row: 4 };
    const groups = unmatchedCreators([a, { ...a, row: 3 }, b, { ...b, row: 5, unmatchedCreator: '新名称' }, row]);
    expect(groups.map(g => [g.projectId, g.source, g.count])).toEqual([[15, '原名', 2], [16, '原名', 1], [16, '新名称', 1]]);
    const previous = previousCreators(groups, { canAdd: true,
      projects: { 15: [{ label: '甲', value: 13 }], 16: [{ label: '乙', value: 14 }] } });
    const manual = { ...previous, [groups[1].key]: 14 };
    expect(creatorChoices(groups, previous)).toEqual([{ projectId: 15, source: '原名', target: 13 }]);
    const batch = setBatchAdd(groups, manual, true);
    expect(creatorChoices(groups, batch)).toEqual([
      { projectId: 15, source: '原名', target: 13 },
      { projectId: 16, source: '原名', target: 14 },
      { projectId: 16, source: '新名称', target: 'add' },
    ]);
    expect(setBatchAdd(groups, batch, false)).toEqual(manual);
    expect(creatorChoices([], batch)).toEqual([]);
    expect(previousCreators(groups, { canAdd: false, projects: { 16: [{ label: '乙', value: 14 }] } }, batch))
      .toEqual({ [groups[1].key]: 14 });
    expect(previousCreators(groups, { canAdd: true, projects: {} }, batch))
      .toEqual({ [groups[2].key]: 'add' });
  });

  it('只统计能写入的同项目同达人关联，跳过和错误行均不增加人数', () => {
    const a = { ...row, projectId: 15, willAddCreator: true };
    expect(classifyRows([a, { ...a, row: 3 }, { ...a, projectId: 16, row: 4 },
      { ...a, creatorName: '甲', outcome: 'skip', row: 5 }, { ...a, creatorName: '乙', outcome: 'error', row: 6 },
    ]).creatorCount).toBe(2);
  });

  it('导出保留筛选条件，不受当前分页范围限制', () => {
    paymentExcel.export({ view: 'all', pageSize: 20, pageNo: 3, currency: 'USD' });
    expect(vi.mocked(apiRequest).mock.calls.at(-1)?.[1]?.download).toBe(true);
    expect(vi.mocked(apiRequest).mock.calls.at(-1)?.[1]?.params).toEqual({ view: 'all', currency: 'USD' });
  });

  it('合并重名条目并保留影响行数，已失效的上次选择不能带出', () => {
    const unknown = { ...row, unmatchedProject: '原项目', unmatchedApplicant: '同事甲', suggestedProject: 5, suggestedApplicant: 7 };
    const batch = [unknown, { ...unknown, row: 3 }, { ...unknown, row: 4, unmatchedApplicant: '同事乙', suggestedApplicant: 8 }];
    const names = unmatchedNames(batch);
    expect([...names.projects]).toEqual([['原项目', 3]]);
    expect([...names.employees]).toEqual([['同事甲', 2], ['同事乙', 1]]);
    expect(previousMatches(batch, { projects: [{ value: 5, label: '新项目' }], employees: [{ value: 8, label: '乙' }] }))
      .toEqual({ projects: { 原项目: 5 }, employees: { 同事乙: 8 } });
  });

  it('五种状态均可导入，只有新增的已付款逐币计入合计', () => {
    const batch = classifyRows([row, { ...row, row: 3, amount: '90071992547409.92' },
      { ...row, row: 4, currency: 'CNY' }, { ...row, row: 5, outcome: 'approved' },
      { ...row, row: 6, outcome: 'pending' }, { ...row, row: 7, outcome: 'returned' },
      { ...row, row: 8, outcome: 'withdrawn' }, { ...row, row: 9, outcome: 'skip' },
      { ...row, row: 10, outcome: 'error' }]);
    expect(batch.eligible).toEqual([2, 3, 4, 5, 6, 7, 8]);
    expect(batch.problems.map(r => r.row)).toEqual([9, 10]);
    expect(batch.totals).toEqual([{ currency: 'USD', count: 2, amount: '90071992547420.04' },
      { currency: 'CNY', count: 1, amount: '10.12' }]);
  });
});
