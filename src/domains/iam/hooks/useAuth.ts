import { useState } from 'react';
import { history, useModel } from '@umijs/max';
import { message } from 'antd';
import { authService } from '../services/authService';
import type { LoginPayload, TokenPayload } from '../types';
import { clearTokens, setSession } from '@/shared/utils/storage';
import { readyState } from '../utils/staffMenus';
import { withSessionLock } from '@/shared/api/authSession';
import { t } from '@/shared/messages';

const changeKey = 'jumoon.session.change';

export function observeSessionChange(event: StorageEvent) {
  if (event.key === changeKey) window.location.reload();
}

function notifySessionChange() {
  localStorage.setItem(changeKey, crypto.randomUUID());
}

export function useAuth() {
  const [loading, setLoading] = useState(false);
  const { refresh, setInitialState } = useModel('@@initialState');

  async function enter(issue: () => Promise<TokenPayload>) {
    setLoading(true);
    try {
      const tokens = await withSessionLock(async () => {
        const next = await issue();
        const { permissionInfo, ...session } = next;
        setSession(session);
        notifySessionChange();
        return next;
      });
      const info = tokens.permissionInfo;
      if (!tokens.mustChangePassword && info) await setInitialState(readyState(info));
      else await refresh();
      history.replace(tokens.mustChangePassword ? '/change-password' : '/');
    } finally {
      setLoading(false);
    }
  }

  async function logout() {
    setLoading(true);
    try {
      await withSessionLock(async () => {
        await authService.logout();
        clearTokens();
        notifySessionChange();
      });
      await setInitialState({ status: 'guest' });
      history.replace('/login');
      message.success(t('layout.loggedOut'));
    } finally {
      setLoading(false);
    }
  }

  return {
    loading,
    logout,
    login: (data: LoginPayload) => enter(() => authService.login(data)),
    changePassword: (data: { oldPassword: string; newPassword: string }) =>
      enter(() => authService.changePassword(data)),
  };
}
