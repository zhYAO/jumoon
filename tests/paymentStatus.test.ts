import { readFileSync } from 'node:fs';
import { expect, it, vi } from 'vitest';
import { states } from '@/domains/finance/requests';

vi.mock('@/shared/api/client', () => ({ apiRequest: vi.fn() }));

function luminance(hex: string) {
  const [r, g, b] = [0, 2, 4].map(offset => {
    const value = parseInt(hex.slice(offset, offset + 2), 16) / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

const styles = readFileSync('src/pages/Finance/index.less', 'utf8');

it.each(Object.entries(states))('付款状态 %s 有中文名称，文字对比度至少 4.5', (state, label) => {
  expect(label).toMatch(/\p{Script=Han}/u);
  const rule = styles.match(new RegExp('\\.' + state + '\\b[^{}]*\\{([^{}]*)\\}'))?.[1] ?? '';
  const text = rule.match(/\bcolor:\s*#([\da-f]{6})\b/i)?.[1];
  const background = rule.match(/\bbackground(?:-color)?:\s*#([\da-f]{6})\b/i)?.[1];
  if (!text || !background) throw new Error('请为状态标签指定文字和背景色');
  const a = luminance(text);
  const b = luminance(background);
  expect((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)).toBeGreaterThanOrEqual(4.5);
});
