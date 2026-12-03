import { Dropdown } from 'antd';
import { LogoutOutlined } from '@ant-design/icons';
import { useAuth } from '../hooks/useAuth';
import { t } from '@/shared/messages';

const roleLabels: Record<string, string> = {
  super_admin: 'superAdmin', manager: 'manager', executive: 'executive', pm: 'pm',
  bd: 'bd', operator: 'operator', finance: 'finance',
};

export function StaffAccountMenu({ name, roles }: { name: string; roles: string[] }) {
  const { logout, loading } = useAuth();
  const roleText = roles.map((role) => roleLabels[role] ? t('layout.role.' + roleLabels[role]) : role).join(' / ');
  return (
    <Dropdown
      trigger={['click']}
      placement="topLeft"
      menu={{
        items: [
          { key: 'logout', icon: <LogoutOutlined />, label: t('layout.logout'), disabled: loading, onClick: logout },
        ],
      }}
    >
      <button type="button" className="jumoon-account" title={[name, roleText].filter(Boolean).join(' · ')} aria-label={name}>
        <span className="jumoon-account-avatar" aria-hidden>{Array.from(name)[0]?.toUpperCase()}</span>
        <span className="jumoon-account-details">
          <strong>{name}</strong>
          <small>{roleText}</small>
        </span>
      </button>
    </Dropdown>
  );
}
