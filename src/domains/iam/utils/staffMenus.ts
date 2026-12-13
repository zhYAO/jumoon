import staffRoutes from '../../../../config/staffRoutes.json';
import { createElement } from 'react';
import { SidebarIcon } from '@/shared/icons/SidebarIcon';
import type { MenuNode } from '../types';
import type { MenuDataItem } from '@ant-design/pro-components';
import { renderMenuIcon } from '@/shared/icons/renderMenuIcon';
import { joinMenuPath } from '@/shared/icons/menuIcons';

const openRoutes: ReadonlySet<string> = new Set(staffRoutes.map(route => route.path));

export function staffMenus(nodes: MenuNode[], opened = openRoutes, parent = ''): MenuNode[] {
  return nodes.flatMap((node) => {
    const path = joinMenuPath(parent, node.path);
    const children = staffMenus(node.children ?? [], opened, path);
    return children.length || opened.has(path) ? [{ ...node, path, children }] : [];
  });
}

export function pagePaths(nodes: MenuNode[]): string[] {
  return nodes.flatMap((node) =>
    node.children?.length ? pagePaths(node.children) : node.path ? [node.path] : [],
  );
}

export function layoutMenus(nodes: MenuNode[]): MenuDataItem[] {
  return nodes.map((node) => ({
    name: node.name,
    path: node.path ?? undefined,
    icon: node.path === '/system' || node.path === '/campaigns'
      ? createElement(SidebarIcon, { name: 'briefcase' })
      : renderMenuIcon(node.icon),
    children: node.children?.length ? layoutMenus(node.children) : undefined,
  }));
}
