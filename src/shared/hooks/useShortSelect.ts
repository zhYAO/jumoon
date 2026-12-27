import { theme, type RefSelectProps } from 'antd';
import { useCallback, useEffect, useRef, useState } from 'react';

const maxRows = 6;

export function shortListHeight(above: number, below: number, rowHeight: number) {
  // 弹层与选择框的间距 4px，加上面板上下各 4px 的内边距。
  const rows = Math.floor((Math.max(above, below) - 12) / rowHeight);
  return Math.max(1, Math.min(maxRows, rows)) * rowHeight;
}

/** 只用于短选项。让 Select 自己管理键盘导航和超出可用空间后的滚动。 */
export function useShortSelect() {
  const ref = useRef<RefSelectProps>(null);
  const { token: { controlHeight } } = theme.useToken();
  const [height, setHeight] = useState<number>();
  const open = height !== undefined;

  const measure = useCallback(() => {
    const box = ref.current?.nativeElement?.getBoundingClientRect();
    if (!box) return;
    const viewport = window.visualViewport;
    const top = viewport?.offsetTop ?? 0;
    const bottom = top + (viewport?.height ?? window.innerHeight);
    setHeight(shortListHeight(box.top - top, bottom - box.bottom, controlHeight));
  }, [controlHeight]);

  useEffect(() => {
    if (!open) return;
    const viewport = window.visualViewport ?? window;
    viewport.addEventListener('resize', measure);
    window.addEventListener('scroll', measure, true);
    return () => {
      viewport.removeEventListener('resize', measure);
      window.removeEventListener('scroll', measure, true);
    };
  }, [open, measure]);

  return {
    ref,
    listHeight: height ?? maxRows * controlHeight,
    onOpenChange: (next: boolean) => next ? measure() : setHeight(undefined),
  };
}
