import { Modal } from 'antd';
import { lazy, type ComponentType } from 'react';

function DialogUnavailable({ close }: { close: () => void }) {
  return <Modal open centered title="暂时无法打开弹窗" okText="刷新页面" cancelText="取消"
    onOk={() => window.location.reload()} onCancel={close}>
    页面可能已更新或网络连接中断。请检查连接，刷新页面后再试。
  </Modal>;
}

// 旧标签页可能仍在请求上一版的异步资源。只替换打不开的弹窗，保留列表和筛选。
function lazyDialog<Props extends { close: () => void }>(load: () => Promise<ComponentType<Props>>) {
  return lazy<ComponentType<Props>>(async () => {
    try {
      return { default: await load() };
    } catch {
      return { default: DialogUnavailable };
    }
  });
}

export const NewPayment = lazyDialog(() => import('./PaymentDialog').then(module => module.NewPayment));
export const ExistingPayment = lazyDialog(() => import('./PaymentDialog').then(module => module.ExistingPayment));
export const PaymentExcelDialog = lazyDialog(() => import('./PaymentExcelDialog').then(module => module.default));
