import { describe, expect, it } from 'vitest';
import { t } from '@/shared/messages';

describe('后台中文文案', () => {
  it('保留数量零和含特殊字符的业务值', () => {
    expect(t('system.user.count', { total: 0 })).toBe('共 0 条');
    expect(t('system.log.failWith', { code: 422, msg: '$&' })).toBe('失败（422：$&）');
  });

  it('未知日志字段返回原标识供调用方回退显示', () => {
    expect(t('system.log.unknown')).toBe('system.log.unknown');
  });
});
