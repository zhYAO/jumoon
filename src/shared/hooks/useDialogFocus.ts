import { useEffect, useMemo } from 'react';

/** Capture the launcher before the portal moves focus, including while detail data loads. */
export function useDialogFocus(open = true) {
  const launcher = useMemo(() => {
    if (!open || typeof document === 'undefined') return null;
    return document.activeElement instanceof HTMLElement ? document.activeElement : null;
  }, [open]);

  useEffect(() => {
    if (!launcher) return;
    return () => {
      requestAnimationFrame(() => {
        if (launcher.isConnected && document.activeElement === document.body) {
          launcher.focus({ preventScroll: true });
        }
      });
    };
  }, [launcher]);
}
