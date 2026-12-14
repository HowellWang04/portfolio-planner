import { useCallback, useEffect, useEffectEvent, useRef, useState } from 'react';

export interface Resource<T> {
  data: T | undefined;
  error: string;
  loading: boolean;
  /** Load again, keeping the current data on screen until the new data arrives. */
  reload: () => Promise<void>;
}

interface Result<T> {
  key: string | null;
  tick: number;
  data?: T;
  error: string;
}

const messageOf = (e: unknown) => (e instanceof Error ? e.message : String(e));

/**
 * Loads `load()` whenever `key` changes, and again on `reload()`. An answer for an old key is
 * dropped, so a slow response for one project never replaces the project the student has
 * since opened. Pass `null` as the key to load nothing.
 */
export function useResource<T>(key: string | null, load: () => Promise<T>): Resource<T> {
  const [tick, setTick] = useState(0);
  const [result, setResult] = useState<Result<T>>({ key: null, tick: -1, error: '' });
  const waiting = useRef<Array<() => void>>([]);
  const runLoad = useEffectEvent(() => load());

  useEffect(() => {
    if (key === null) return;
    let live = true;
    runLoad()
      .then(
        data => live && setResult({ key, tick, data, error: '' }),
        (e: unknown) =>
          live &&
          setResult(prev => ({ key, tick, data: prev.key === key ? prev.data : undefined, error: messageOf(e) })),
      )
      .finally(() => {
        // A load that was replaced leaves its waiters to the load that replaced it.
        if (!live) return;
        const done = waiting.current;
        waiting.current = [];
        done.forEach(resolve => resolve());
      });
    return () => {
      live = false;
    };
  }, [key, tick]);

  const reload = useCallback(
    () =>
      key === null
        ? Promise.resolve()
        : new Promise<void>(resolve => {
            waiting.current.push(resolve);
            setTick(t => t + 1);
          }),
    [key],
  );

  const fresh = result.key === key;
  return {
    data: fresh ? result.data : undefined,
    error: fresh ? result.error : '',
    loading: key !== null && (!fresh || result.tick !== tick),
    reload,
  };
}
