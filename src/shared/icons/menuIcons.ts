export type MenuIconItem = {
  name: string;
  label: string;
  aliases: string[];
};

/** 侧栏/菜单管理用的图标目录（Outlined，风格统一）。 */
export const MENU_ICON_CATALOG: MenuIconItem[] = [
  { name: 'HomeOutlined', label: '首页', aliases: ['home'] },
  { name: 'SettingOutlined', label: '设置', aliases: ['settings', 'setting'] },
  { name: 'UserOutlined', label: '用户', aliases: ['user'] },
  { name: 'TeamOutlined', label: '团队/角色', aliases: ['role', 'team'] },
  { name: 'MenuOutlined', label: '菜单', aliases: ['menu'] },
  { name: 'ApartmentOutlined', label: '组织/部门', aliases: ['tree', 'dept', 'apartment'] },
  { name: 'AppstoreOutlined', label: '应用', aliases: ['app', 'appstore'] },
  { name: 'DashboardOutlined', label: '仪表盘', aliases: ['dashboard'] },
  { name: 'SafetyCertificateOutlined', label: '权限', aliases: ['safety', 'permission'] },
  { name: 'LockOutlined', label: '锁定', aliases: ['lock'] },
  { name: 'KeyOutlined', label: '密钥', aliases: ['key'] },
  { name: 'IdcardOutlined', label: '证件', aliases: ['idcard'] },
  { name: 'AuditOutlined', label: '审计', aliases: ['audit'] },
  { name: 'SolutionOutlined', label: '方案', aliases: ['solution'] },
  { name: 'ProfileOutlined', label: '档案', aliases: ['profile'] },
  { name: 'ProjectOutlined', label: '项目', aliases: ['project'] },
  { name: 'ClusterOutlined', label: '集群', aliases: ['cluster'] },
  { name: 'BankOutlined', label: '机构', aliases: ['bank'] },
  { name: 'ShopOutlined', label: '店铺', aliases: ['shop'] },
  { name: 'WalletOutlined', label: '钱包', aliases: ['wallet', 'finance'] },
  { name: 'FundOutlined', label: '资金', aliases: ['fund'] },
  { name: 'BarChartOutlined', label: '图表', aliases: ['chart', 'bar-chart'] },
  { name: 'RobotOutlined', label: 'AI助手', aliases: ['robot', 'ai', 'assistant'] },
  { name: 'TableOutlined', label: '表格', aliases: ['table'] },
  { name: 'FileTextOutlined', label: '文档', aliases: ['file', 'file-text'] },
  { name: 'FolderOutlined', label: '文件夹', aliases: ['folder'] },
  { name: 'ContainerOutlined', label: '容器', aliases: ['container'] },
  { name: 'DatabaseOutlined', label: '数据库', aliases: ['database'] },
  { name: 'CloudOutlined', label: '云', aliases: ['cloud'] },
  { name: 'DesktopOutlined', label: '桌面', aliases: ['desktop'] },
  { name: 'ControlOutlined', label: '控制', aliases: ['control'] },
  { name: 'ToolOutlined', label: '工具', aliases: ['tool'] },
  { name: 'CalendarOutlined', label: '日历', aliases: ['calendar'] },
  { name: 'ScheduleOutlined', label: '日程', aliases: ['schedule'] },
  { name: 'BellOutlined', label: '通知', aliases: ['bell'] },
  { name: 'NotificationOutlined', label: '公告', aliases: ['notification'] },
  { name: 'MailOutlined', label: '邮件', aliases: ['mail'] },
  { name: 'MessageOutlined', label: '消息', aliases: ['message'] },
  { name: 'CommentOutlined', label: '评论', aliases: ['comment'] },
  { name: 'TagsOutlined', label: '标签', aliases: ['tag', 'tags'] },
  { name: 'BookOutlined', label: '知识库', aliases: ['book'] },
  { name: 'PictureOutlined', label: '图片', aliases: ['picture', 'image'] },
  { name: 'InboxOutlined', label: '收件箱', aliases: ['inbox'] },
  { name: 'PaperClipOutlined', label: '附件', aliases: ['paperclip', 'attach'] },
  { name: 'SearchOutlined', label: '搜索', aliases: ['search'] },
  { name: 'CompassOutlined', label: '导航', aliases: ['compass'] },
  { name: 'GlobalOutlined', label: '全球', aliases: ['global', 'world'] },
  { name: 'CrownOutlined', label: '皇冠', aliases: ['crown'] },
  { name: 'TrophyOutlined', label: '奖杯', aliases: ['trophy'] },
  { name: 'GiftOutlined', label: '礼物', aliases: ['gift'] },
];

const BY_NAME = new Map(MENU_ICON_CATALOG.map((item) => [item.name.toLowerCase(), item]));
const BY_ALIAS = new Map<string, MenuIconItem>();
for (const item of MENU_ICON_CATALOG) {
  for (const alias of item.aliases) {
    BY_ALIAS.set(alias.toLowerCase(), item);
  }
}

export function normalizePath(path?: string | null): string {
  if (!path) return '';
  const trimmed = path.trim();
  if (!trimmed) return '';
  const withSlash = trimmed.startsWith('/') ? trimmed : `/${trimmed}`;
  return withSlash.replace(/\/+$/, '') || '/';
}

export function joinMenuPath(parentPath: string, path?: string | null): string {
  if (!path) return parentPath;
  if (path.startsWith('/')) return normalizePath(path);
  if (!parentPath) return normalizePath(path);
  return normalizePath(`${parentPath}/${path}`);
}

/** 把表单/数据库里的图标值收成目录中的标准名。未知值原样返回。 */
export function resolveMenuIconName(raw?: string | null): string | null {
  if (raw == null) return null;
  const key = raw.trim();
  if (!key) return null;
  const lower = key.toLowerCase();
  const found = BY_NAME.get(lower) || BY_ALIAS.get(lower);
  if (found) return found.name;
  return key;
}

export function getMenuIconItem(raw?: string | null): MenuIconItem | null {
  const name = resolveMenuIconName(raw);
  if (!name) return null;
  return BY_NAME.get(name.toLowerCase()) || null;
}
