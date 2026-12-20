import type { PaymentFields } from './requests';

// 切换关联时清空原达人的资料，不能把旧收款账号或截图带到新申请里。
export function paymentDependents(changes: Partial<PaymentFields>) {
  if ('projectId' in changes || 'creatorName' in changes) {
    return {
      ...('projectId' in changes ? { creatorName: undefined } : {}),
      payeeName: changes.creatorName,
      country: '',
      payeeInfo: '',
      cooperationDate: null,
      cooperationCompletedDate: null,
      attachment: undefined,
    };
  }
  if ('payeeName' in changes) return { payeeInfo: '' };
}

export function formatAmount(amount: string) {
  const [whole, fraction = ''] = amount.split('.');
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + '.' + fraction.padEnd(2, '0');
}
