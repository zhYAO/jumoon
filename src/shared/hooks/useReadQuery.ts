import { useEffect, useState } from 'react';

import { isAbortError } from '@/shared/api/client';

type Result<T> = { loading: true } | { loading: false; data: T } | { loading: false; error: string };

/** Keep only the response for the currently open record or submitted filters. */
export function useReadQuery<P, T>(load: (params: P, signal: AbortSignal) => Promise<T>, params: P) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<Result<T>>({ loading: true });
  useEffect(() => {
    const controller = new AbortController();
    setResult({ loading: true });
    load(params, controller.signal).then(data => !controller.signal.aborted && setResult({ loading: false, data }))
      .catch((error: Error) => !isAbortError(error) && !controller.signal.aborted && setResult({ loading: false, error: error.message }));
    return () => controller.abort();
  }, [load, params, attempt]);
  return { result, retry: () => setAttempt(n => n + 1) };
}
