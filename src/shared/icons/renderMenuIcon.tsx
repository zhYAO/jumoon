import { BankOutlined, BarChartOutlined, SettingOutlined, UserOutlined, WalletOutlined } from '@ant-design/icons';
import React from 'react';
import { resolveMenuIconName } from './menuIcons';

const sidebarIcons = new Map(Object.entries({
  BankOutlined, BarChartOutlined, SettingOutlined, UserOutlined, WalletOutlined,
}));

/** 把图标名渲染成侧栏/表格可用的节点；未知名称不渲染，避免出现破图。 */
export function renderMenuIcon(raw?: string | null, props?: { style?: React.CSSProperties }) {
  const Icon = sidebarIcons.get(resolveMenuIconName(raw) ?? '');
  return Icon && React.createElement(Icon, props);
}
