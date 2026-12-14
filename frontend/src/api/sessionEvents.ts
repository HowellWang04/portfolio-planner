/**
 * Tells the session that the server no longer knows who is asking: any call but sign-in and
 * GET /me answered 401, for example after the 8-hour session cookie expired. The session then
 * shows the sign-in page instead of an error on whatever screen the user was on.
 */
const listeners = new Set<() => void>();

export function onSessionEnded(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function sessionEnded() {
  listeners.forEach(listener => listener());
}
