import type { ReactNode } from 'react';

export function ErrorBanner({ message, children }: { message: string; children?: ReactNode }) {
  return (
    <div className="banner banner-error" role="alert">
      <strong>{message}</strong>
      {children && <div className="actions">{children}</div>}
    </div>
  );
}
