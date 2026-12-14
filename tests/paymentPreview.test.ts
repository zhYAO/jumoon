import { afterEach, expect, it, vi } from 'vitest';
import { capturePreviewEscape } from '@/pages/Finance/previewEscape';

afterEach(() => {
  vi.unstubAllGlobals();
});

function keydown(key: string) {
  const event = Object.assign(new Event('keydown', { bubbles: true, cancelable: true }), { key });
  document.dispatchEvent(event);
  return event;
}

it('图片预览在捕获阶段拦截 Esc，关闭后下一次 Esc 留给审批框', () => {
  vi.stubGlobal('document', new EventTarget());
  const listen = vi.spyOn(document, 'addEventListener');
  const close = vi.fn();
  const detach = capturePreviewEscape(close);
  expect(listen).toHaveBeenCalledWith('keydown', expect.any(Function), { capture: true });

  const first = keydown('Escape');
  expect(first.cancelBubble).toBe(true);
  expect(first.defaultPrevented).toBe(true);
  expect(close).toHaveBeenCalledTimes(1);

  detach();
  const second = keydown('Escape');
  expect(second.cancelBubble).toBe(false);
  expect(second.defaultPrevented).toBe(false);
  expect(close).toHaveBeenCalledTimes(1);
});

it('预览不拦截其他按键，用鼠标关闭后也能解除监听', () => {
  vi.stubGlobal('document', new EventTarget());
  const close = vi.fn();
  const detach = capturePreviewEscape(close);
  const tab = keydown('Tab');
  expect(tab.cancelBubble).toBe(false);
  expect(tab.defaultPrevented).toBe(false);
  detach();
  keydown('Escape');
  expect(close).not.toHaveBeenCalled();
});
