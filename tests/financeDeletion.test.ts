import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import type { Payment } from '@/domains/finance/queries';
import { DeletePayment } from '@/pages/Finance/DeletePayment';

vi.mock('@umijs/max', () => ({ history: {}, request: vi.fn() }));

const paid: Payment = {
  id: 88, requestId: 3, canDelete: true, version: 5, applicationNo: 'TEST-1', creatorName: '测试',
  applicant: '本人', method: 'Bank', currency: 'USD', amount: '12.34', paidAt: '2026-12-01',
  hasReceipt: false, projectId: 2,
};

describe('付款删除入口', () => {
  function render(row: Payment) {
    return renderToStaticMarkup(createElement(DeletePayment, { row, refresh: vi.fn() }));
  }

  it('授权的已付款记录可以删除', () => {
    expect(render(paid)).toContain('删除');
  });

  it('没有权限或缺少原始单据、版本时隐藏删除', () => {
    expect(render({ ...paid, canDelete: false })).toBe('');
    expect(render({ ...paid, requestId: null })).toBe('');
    expect(render({ ...paid, version: null })).toBe('');
  });
});
