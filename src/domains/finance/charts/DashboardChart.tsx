import { Button } from 'antd';
import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import type { DashboardChartOption } from './chartOptions';

function ChartUnavailable() {
  return <span role="status">图表暂时无法加载
    <Button type="link" onClick={() => window.location.reload()}>刷新页面</Button>
  </span>;
}

// lazy 会缓存失败后的替代组件。重新进入看板时让浏览器有机会重新加载图表包。
function createRenderer() {
  return lazy(() => import('./ChartRenderer').catch(() => ({ default: ChartUnavailable })));
}

type ChartProps = {
  option: DashboardChartOption;
  height?: number;
};

export function DashboardChart({ option, height = 260 }: ChartProps) {
  const container = useRef<HTMLDivElement>(null);
  const [ChartRenderer] = useState(createRenderer);
  const [showChart, setShowChart] = useState(false);

  useEffect(() => {
    const element = container.current;
    if (!element || typeof IntersectionObserver === 'undefined') {
      setShowChart(true);
      return;
    }

    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) {
        observer.disconnect();
        setShowChart(true);
      }
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  return (
    <div ref={container} style={{ height, overflow: 'clip' }}>
      {showChart && (
        <Suspense fallback={<span role="status">图表加载中…</span>}>
          <ChartRenderer option={option} />
        </Suspense>
      )}
    </div>
  );
}
