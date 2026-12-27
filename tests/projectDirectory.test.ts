import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import ProjectDirectory from '@/pages/Campaigns/ProjectDirectory';

const access = vi.hoisted(() => ({ canProjectCreate: true }));
vi.mock('@umijs/max', () => ({ history: {}, request: vi.fn(), useAccess: () => access }));
vi.mock('@/shared/hooks/useReadQuery', () => ({
  useReadQuery: () => ({
    result: { loading: false, data: { total: 4, list: [
      { id: 1, code: 'JM-1', name: '同事的项目', creators: [{ name: '林', membershipId: 1, otherProjects: [] }], paymentCount: 0, canDelete: false },
      { id: 2, code: 'JM-2', name: '自己的空项目', creators: [], paymentCount: 0, canDelete: true },
      { id: 3, code: 'JM-3', name: '测试 1', creators: [], paymentCount: 2, canDelete: false },
      { id: 4, code: 'JM-4', name: '合作中', creators: [{ name: '陈', membershipId: 2, otherProjects: [] }], paymentCount: 5, canDelete: false },
    ] } }, retry: vi.fn(),
  }),
}));

describe('项目列表', () => {
  it('按新建项目权限开放全部添加入口，展开和删除与维护达人权限独立', () => {
    access.canProjectCreate = true;
    const html = renderToStaticMarkup(createElement(ProjectDirectory));
    expect(html).toContain('搜索项目名称或达人名称');
    expect(html).not.toMatch(/项目编号|JM-[12]/);
    expect(html).toContain('达人数');
    expect(html).toContain('10 条 / 页');
    expect(html).toContain('查看 同事的项目 的达人');
    expect(html.match(/添加达人/g)).toHaveLength(4);
    expect(html).toContain('新建项目');
    expect(html).toContain('共 4 个项目');
    access.canProjectCreate = false;
    const readOnly = renderToStaticMarkup(createElement(ProjectDirectory));
    expect(readOnly).not.toContain('添加达人');
    expect(readOnly).not.toContain('新建项目');
    expect(readOnly).toContain('查看 同事的项目 的达人');
  });

  it.each([true, false])('每行都有删除按钮，只有无关联的项目可用（新建权限 %s）', canCreate => {
    access.canProjectCreate = canCreate;
    const html = renderToStaticMarkup(createElement(ProjectDirectory));
    const buttons = html.match(/<button\b[^>]*><span>删除<\/span><\/button>/g) ?? [];
    expect(buttons).toHaveLength(4);
    expect(buttons.map(button => button.includes('disabled='))).toEqual([true, false, true, true]);
    expect(buttons[0]).toContain('仍关联 1 名达人，暂时无法删除');
    expect(buttons[1]).not.toContain('aria-description');
    expect(buttons[2]).toContain('仍关联 2 笔付款单，暂时无法删除');
    expect(buttons[3]).toContain('仍关联 1 名达人和 5 笔付款单，暂时无法删除');
  });
});
