import { useEffect, useState } from 'react';

type Result<T> = { loading: true } | { loading: false; data: T } | { loading: false; error: string };

/** Keep only the response for the currently open record or submitted filters. */
export function useReadQuery<P, T>(load: (params: P) => Promise<T>, params: P) {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<Result<T>>({ loading: true });
  useEffect(() => {
    let active = true;
    setResult({ loading: true });
    load(params).then(data => active && setResult({ loading: false, data }))
      .catch((error: Error) => active && setResult({ loading: false, error: error.message }));
    return () => { active = false; };
  }, [load, params, attempt]);
  return { result, retry: () => setAttempt(n => n + 1) };
}
