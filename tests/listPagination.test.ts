import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import { ListPagination } from '@/shared/components/ListPagination';
import { LocalPage } from '@/shared/components/ListPagination/LocalPage';
import { DEFAULT_PAGE_SIZE, PAGE_SIZE_OPTIONS } from '@/shared/constants/pagination';

describe('统一列表分页', () => {
  it('每页默认 10 条，页码前使用统一选择框，小列表仍能切换条数', () => {
    expect(DEFAULT_PAGE_SIZE).toBe(10);
    expect(PAGE_SIZE_OPTIONS).toEqual([10, 20, 50, 100]);
    for (const total of [0, 4, 113]) {
      const html = renderToStaticMarkup(createElement(ListPagination, {
        current: 1, pageSize: DEFAULT_PAGE_SIZE, total, onChange: () => {},
      }));
      expect(html).toContain('每页条数');
      expect(html).toContain('10 条 / 页');
      expect(html.indexOf('每页条数')).toBeLessThan(html.indexOf('ant-pagination-prev'));
    }
  });
  it('本地预览只渲染当前十条，保留完整总数', () => {
    const html = renderToStaticMarkup(createElement(LocalPage<number>, {
      rows: Array.from({ length: 43 }, (_, i) => i + 1),
      label: '达人列表', className: 'members', children: rows => rows.map(i => createElement('i', { key: i }, i)),
    }));
    expect(html.match(/<i>/g)).toHaveLength(10);
    expect(html).toContain('共 43 条');
    expect(html).toContain('达人列表每页条数');
  });
});
