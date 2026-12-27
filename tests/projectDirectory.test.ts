import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import ProjectDirectory from '@/pages/Campaigns/ProjectDirectory';

const access = vi.hoisted(() => ({ canProjectCreate: true }));
vi.mock('@umijs/max', () => ({ history: {}, request: vi.fn(), useAccess: () => access }));
vi.mock('@/shared/hooks/useReadQuery', () => ({
  useReadQuery: () => ({
    result: { loading: false, data: { total: 2, list: [
      { id: 1, code: 'JM-1', name: '同事的项目', creators: [{ name: '林', membershipId: 1, otherProjects: [] }], canDelete: false },
      { id: 2, code: 'JM-2', name: '自己的空项目', creators: [], canDelete: true },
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
    expect(html.match(/添加达人/g)).toHaveLength(2);
    expect(html).toContain('新建项目');
    expect(html.match(/删除/g)).toHaveLength(1);
    expect(html).toContain('共 2 个项目');
    access.canProjectCreate = false;
    const readOnly = renderToStaticMarkup(createElement(ProjectDirectory));
    expect(readOnly).not.toContain('添加达人');
    expect(readOnly).not.toContain('新建项目');
    expect(readOnly).toContain('查看 同事的项目 的达人');
    expect(readOnly.match(/删除/g)).toHaveLength(1);
  });
});
