import { Tooltip } from 'antd';
import { useEffect, useRef, useState, type ReactElement } from 'react';

type Props = {
  children: string;
  className?: string;
  fullText?: string;
  renderButton?: (text: ReactElement) => ReactElement;
};

/** 只让实际省略了内容的单元格进入键盘焦点顺序。 */
export function TableText({ children, className = '', fullText = children, renderButton }: Props) {
  const ref = useRef<HTMLSpanElement>(null);
  const [clipped, setClipped] = useState(false);
  const showDetails = clipped || fullText !== children;
  const interactive = Boolean(renderButton);

  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    const observer = new ResizeObserver(() => setClipped(node.scrollWidth > node.clientWidth));
    observer.observe(node);
    return () => observer.disconnect();
  }, [children, showDetails, interactive]);

  const text = <span ref={ref} className={`jumoon-table-text ${className}`} tabIndex={showDetails && !interactive ? 0 : undefined}>
    {children}
  </span>;
  const target = renderButton ? renderButton(text) : text;
  return showDetails
    ? <Tooltip title={fullText} trigger={['hover', 'focus']}
      styles={interactive ? { root: { pointerEvents: 'none' } } : undefined}>{target}</Tooltip>
    : target;
}
