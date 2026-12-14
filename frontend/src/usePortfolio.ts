import { useCallback, useEffect, useState } from 'react';
import { api } from './api/client';
import { useResource } from './useResource';

/** Everything that shows the portfolio (the page and the top bar) and must hear when it changes. */
const listeners = new Set<() => void>();

/**
 * The student's current portfolio: the most recent one. The app works on one target role at a
 * time; the backend lists the newest first. `reload()` also tells the top bar, so the target
 * role it shows follows a new or re-extracted posting.
 */
export function usePortfolio() {
  const list = useResource('portfolios', () => api.listPortfolios());
  const { reload: reloadList } = list;
  const reload = useCallback(async () => {
    await reloadList();
    listeners.forEach(notify => notify());
  }, [reloadList]);
  return { ...list, reload, portfolio: list.data?.[0] ?? null };
}

/** A number that goes up each time some page reloads the portfolio. */
export function usePortfolioChanges(): number {
  const [changes, setChanges] = useState(0);
  useEffect(() => {
    const notify = () => setChanges(n => n + 1);
    listeners.add(notify);
    return () => {
      listeners.delete(notify);
    };
  }, []);
  return changes;
}
