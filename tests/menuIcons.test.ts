import { describe, expect, it } from 'vitest';
import { resolveMenuIconName } from '@/shared/icons/menuIcons';

describe('resolveMenuIconName', () => {
  it('空值返回空', () => {
    expect(resolveMenuIconName(null)).toBeNull();
    expect(resolveMenuIconName('')).toBeNull();
    expect(resolveMenuIconName('   ')).toBeNull();
  });

  it('识别 Ant Design 组件名', () => {
    expect(resolveMenuIconName('UserOutlined')).toBe('UserOutlined');
    expect(resolveMenuIconName('useroutlined')).toBe('UserOutlined');
  });

  it('兼容芋道种子里的短名', () => {
    expect(resolveMenuIconName('settings')).toBe('SettingOutlined');
    expect(resolveMenuIconName('user')).toBe('UserOutlined');
    expect(resolveMenuIconName('role')).toBe('TeamOutlined');
    expect(resolveMenuIconName('menu')).toBe('MenuOutlined');
    expect(resolveMenuIconName('tree')).toBe('ApartmentOutlined');
  });

  it('未知名称原样保留，避免把库里的值抹掉', () => {
    expect(resolveMenuIconName('custom-icon')).toBe('custom-icon');
  });
});
