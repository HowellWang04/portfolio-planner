/*
 * Sign-in, shown only in http mode when the server has no session for this browser. The
 * accounts are the backend's demo accounts (backend/app/accounts.py), all with made-up data;
 * the password is set on the server and is never in the frontend.
 */
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { api } from '../api/client';
import type { Me } from '../api/types';
import { ErrorBanner } from '../components/ErrorBanner';
import { usePageTitle } from '../usePageTitle';

const messageOf = (e: unknown) => (e instanceof Error ? e.message : String(e));

export function SignIn({ notice, onSignedIn }: { notice: string; onSignedIn: (me: Me) => void }) {
  usePageTitle('Sign in');
  const [account, setAccount] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const accountRef = useRef<HTMLInputElement>(null);
  const passwordRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    accountRef.current?.focus();
  }, []);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      onSignedIn(await api.login(account.trim(), password));
    } catch (e) {
      // Keep the account, so a mistyped password is the only thing to type again.
      setError(messageOf(e));
      setPassword('');
      setBusy(false);
      passwordRef.current?.focus();
    }
  };

  return (
    <main id="main" className="signin">
      <section className="sheet signin-card" aria-labelledby="signin-title">
        <p className="brand">Portfolio Planner</p>
        <h1 id="signin-title">Sign in</h1>
        <p className="hint">
          Demo accounts: <strong>riley</strong> or <strong>jordan</strong> (students) and <strong>morgan</strong>{' '}
          (reviewer). All of them use the demo password you were given, and all of their data is made up.
        </p>
        {notice && (
          <p className="banner" role="status">
            {notice}
          </p>
        )}
        {error && <ErrorBanner message={error} />}
        <form className="signin-form" onSubmit={e => void submit(e)}>
          <label className="field">
            Account
            <input
              ref={accountRef}
              name="username"
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              maxLength={64}
              value={account}
              onChange={e => setAccount(e.target.value)}
            />
          </label>
          <label className="field">
            Password
            <input
              ref={passwordRef}
              type="password"
              name="password"
              autoComplete="current-password"
              maxLength={200}
              value={password}
              onChange={e => setPassword(e.target.value)}
            />
          </label>
          <button type="submit" className="btn primary" disabled={busy || !account.trim() || !password}>
            {busy ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
      </section>
    </main>
  );
}
