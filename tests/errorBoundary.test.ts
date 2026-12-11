import { Children, createElement, isValidElement, type ReactElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { expect, it, vi } from 'vitest';
import { ErrorBoundary } from '@/shared/components/ErrorBoundary';

it.each(['render', 'chunk'])('%s 异常显示中文恢复按钮', scenario => {
  const boundary = new ErrorBoundary({ children: '业务页' });
  if (scenario === 'render') {
    const failure = new Error('failed render');
    function Broken(): never { throw failure; }
    try {
      renderToStaticMarkup(createElement(Broken));
    } catch (error) {
      expect(error).toBe(failure);
      boundary.state = ErrorBoundary.getDerivedStateFromError(error);
    }
  } else {
    const listen = vi.spyOn(window, 'addEventListener');
    vi.spyOn(boundary, 'setState').mockImplementation(() => { boundary.state = { failed: true }; });
    boundary.componentDidMount();
    const handler = listen.mock.calls.find(([name]) => name === 'unhandledrejection')![1] as EventListener;
    const preventDefault = vi.fn();
    handler({ reason: new Error('Loading chunk 123 failed'), preventDefault } as unknown as Event);
    expect(preventDefault).toHaveBeenCalledOnce();
    boundary.componentWillUnmount();
  }
  const tree = boundary.render() as ReactElement;
  expect(renderToStaticMarkup(tree)).toContain('页面加载失败');
  const button = Children.toArray(tree.props.children).find(node => isValidElement(node) && node.type === 'button') as ReactElement;
  expect(button.props.children).toBe('重新加载页面');
  window.location.reload = vi.fn();
  button.props.onClick();
  expect(window.location.reload).toHaveBeenCalledOnce();
});
