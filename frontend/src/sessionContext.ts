import { createContext, useContext } from 'react';
import type { ResetOptions } from './api/client';
import type { Me, Role } from './api/types';

export interface Session {
  me: Me;
  /** Changes whenever the demo data or role changes, so pages reload. */
  generation: number;
  /** Mock mode only: switch between the demo student and the demo reviewer. */
  previewAs: ((role: Role) => void) | null;
  /** Mock mode only: put the demo data back to its starting state, or start with no portfolio. */
  resetDemo: ((options?: ResetOptions) => void) | null;
  /** http mode only: end the session on the server and show the sign-in page. */
  signOut: (() => Promise<void>) | null;
}

export const SessionContext = createContext<Session | null>(null);

export function useSession(): Session {
  const session = useContext(SessionContext);
  if (!session) throw new Error('useSession must be used inside SessionProvider');
  return session;
}
