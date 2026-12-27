import { useCallback, useLayoutEffect, useRef } from 'react';

export function capturePreviewEscape(close: () => void) {
  // 预览入场时焦点仍可能在审批框内，先于外层弹窗消费本次 Esc。
  function onKeyDown(event: KeyboardEvent) {
    if (event.key !== 'Escape') return;
    event.preventDefault();
    event.stopPropagation();
    close();
  }

  document.addEventListener('keydown', onKeyDown, { capture: true });
  return () => document.removeEventListener('keydown', onKeyDown, { capture: true });
}

export function usePreviewTrigger(visible: boolean, onClose: () => void) {
  const trigger = useRef<HTMLButtonElement>(null);
  const close = useCallback(() => {
    onClose();
    trigger.current?.focus({ preventScroll: true });
  }, [onClose]);

  useLayoutEffect(() => {
    if (visible) return capturePreviewEscape(close);
  }, [visible, close]);

  return { trigger, close };
}
