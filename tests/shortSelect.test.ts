import { describe, expect, it } from 'vitest';
import { shortListHeight } from '@/shared/hooks/useShortSelect';
import { appTheme } from '@/shared/theme';

describe('短菜单按整行展示', () => {
  const row = appTheme.token!.controlHeight!;
  it('在上下任一侧能容纳六项时展示全部六项', () => {
    expect(row).toBe(44);
    expect(shortListHeight(178, 748, row)).toBe(264);
    expect(shortListHeight(350, 120, row)).toBe(264);
    expect(shortListHeight(88, 276, row)).toBe(264);
  });
  it('为面板内边距和触发器间距留出空间，不截断下一行', () => {
    expect(shortListHeight(88, 275, row)).toBe(row * 5);
    expect(shortListHeight(178, 150, row)).toBe(row * 3);
    expect(shortListHeight(0, 0, row)).toBe(row);
  });
  it('跟随行高变化，长菜单最多展示六项', () => {
    expect(shortListHeight(44, 220, 40)).toBe(200);
    expect(shortListHeight(900, 900, 48)).toBe(288);
  });
});
