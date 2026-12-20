import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import type { Payment } from '@/domains/finance/queries';
import type { RequestRow } from '@/domains/finance/requests';
import { buildAccessMap } from '@/domains/iam/utils/accessFactory';
import { DeletePayment } from '@/pages/Finance/DeletePayment';

const session = vi.hoisted(() => ({ canDeletePaidPayment: false }));
vi.mock('@umijs/max', () => ({ history: {}, request: vi.fn(), useAccess: () => session }));

const paid: Payment = {
  id: 88, requestId: 3, canDelete: true, version: 5, applicationNo: 'TEST-1', creatorName: '测试', payeeName: '测试',
  applicant: '本人', method: 'Bank', currency: 'USD', amount: '12.34', paidAt: '2026-12-01',
  hasReceipt: false, projectId: 2,
};

describe('付款删除入口', () => {
  const request: RequestRow = {
    id: 3, version: 5, applicationNo: 'TEST-1', canDelete: true, applicantId: 1, applicant: '本人',
    creatorName: '测试', payeeName: '测试', currency: 'USD', amount: '12.34', state: 'paid', projectId: 2, project: '项目',
    method: 'Bank', createdAt: null,
  };

  function render(row: Payment | RequestRow, isSuperAdmin = true) {
    session.canDeletePaidPayment = buildAccessMap({
      user: { id: 1, username: 'test', email: 'test@example.test', nickname: '本人' },
      isSuperAdmin, roles: [isSuperAdmin ? 'super_admin' : 'manager'], menus: [],
      permissions: ['finance:request:review', 'finance:paid:query'],
    }).canDeletePaidPayment;
    return renderToStaticMarkup(createElement(DeletePayment, { row, refresh: vi.fn() }));
  }

  it('已付款和申请列表均只允许超级管理员看到已付款删除入口', () => {
    for (const row of [paid, request]) {
      expect(render(row, true)).toContain('删除');
      expect(render(row, false)).toBe('');
    }
  });

  it('未付款单仍以服务端的行权限为准', () => {
    expect(render({ ...request, state: 'approved' }, false)).toContain('删除');
    expect(render({ ...request, state: 'pending', canDelete: false }, false)).toBe('');
  });

  it('没有权限或缺少原始单据、版本时隐藏删除', () => {
    expect(render({ ...paid, canDelete: false })).toBe('');
    expect(render({ ...paid, requestId: null })).toBe('');
    expect(render({ ...paid, version: null })).toBe('');
  });
});
