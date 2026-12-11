import { useEffect, useState } from 'react';
import { roleService } from '../services/roleService';

export function useRoleOptions(enabled: boolean, purpose: 'create' | 'edit' = 'create') {
  const [options, setOptions] = useState<{ label: string; value: number }[]>([]);
  const [loading, setLoading] = useState(false);

  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!enabled) return;
    let alive = true;
    setLoading(true);
    setFailed(false);
    roleService
      .listAllSimple(true, true, purpose)
      .then((list) => {
        if (!alive) return;
        setOptions(
          list.map((r) => ({ label: r.name, value: r.id })),
        );
      })
      .catch(() => {
        if (alive) {
          setOptions([]);
          setFailed(true);
        }
      })
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [enabled, purpose, attempt]);

  return { options, loading, failed, retry: () => setAttempt((n) => n + 1) };
}
