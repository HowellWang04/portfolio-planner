import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { ApiError, api, demo, type ResetOptions } from './api/client';
import { onSessionEnded } from './api/sessionEvents';
import type { Me, Role } from './api/types';
import { SignIn } from './pages/SignIn';
import { SessionContext } from './sessionContext';

type State =
  | { status: 'loading' }
  | { status: 'signedIn'; me: Me }
  /** `notice` says why the sign-in page is shown, when it is not the first visit. */
  | { status: 'signedOut'; notice: string }
  | { status: 'error'; message: string };

const messageOf = (e: unknown) => (e instanceof Error ? e.message : String(e));

/**
 * Who is signed in. Mock mode is always signed in as a demo account. In http mode the server's
 * session cookie decides: without one, GET /me answers 401 and the sign-in page is shown, and
 * the same happens when any later call answers 401 because the session has ended.
 */
export function SessionProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<State>({ status: 'loading' });
  const [generation, setGeneration] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const navigate = useNavigate();

  useEffect(() => {
    let live = true;
    api.getMe().then(
      me => live && setState({ status: 'signedIn', me }),
      (e: unknown) => {
        if (!live) return;
        if (e instanceof ApiError && e.status === 401) setState({ status: 'signedOut', notice: '' });
        else setState({ status: 'error', message: messageOf(e) });
      },
    );
    return () => {
      live = false;
    };
  }, [generation, attempt]);

  // Only a signed-in session can end. Requests still in flight when the student signs out answer
  // 401 a moment later; they must not replace "You are signed out" with "Your session has ended".
  useEffect(
    () =>
      onSessionEnded(() =>
        setState(current =>
          current.status === 'signedIn'
            ? { status: 'signedOut', notice: 'Your session has ended. Sign in again to continue where you were.' }
            : current,
        ),
      ),
    [],
  );

  const previewAs = useCallback((role: Role) => {
    demo?.setRole(role);
    setGeneration(g => g + 1);
  }, []);

  const resetDemo = useCallback((options?: ResetOptions) => {
    demo?.reset(options);
    setGeneration(g => g + 1);
  }, []);

  // Errors reach the caller, which says so: the session is only shown as ended once the
  // server has ended it. The next person to sign in starts at their own first step, not on the
  // page the last one left open. (An ended session keeps the address: it is the same person.)
  const signOut = useCallback(async () => {
    await api.logout();
    navigate('/', { replace: true });
    setState({ status: 'signedOut', notice: 'You are signed out.' });
  }, [navigate]);

  if (state.status === 'error') {
    return (
      <div className="banner banner-error" role="alert" style={{ margin: 24 }}>
        <strong>Could not load your account: {state.message}</strong>
        <div className="actions">
          <button type="button" className="btn small" onClick={() => setAttempt(n => n + 1)}>
            Try again
          </button>
        </div>
      </div>
    );
  }
  if (state.status === 'signedOut') {
    return <SignIn notice={state.notice} onSignedIn={me => setState({ status: 'signedIn', me })} />;
  }
  if (state.status === 'loading') return <p className="hint" style={{ margin: 24 }}>Loading…</p>;

  return (
    <SessionContext.Provider
      value={{
        me: state.me,
        generation,
        previewAs: demo ? previewAs : null,
        resetDemo: demo ? resetDemo : null,
        signOut: demo ? null : signOut,
      }}
    >
      {children}
    </SessionContext.Provider>
  );
}
