import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useSession } from '../sessionContext';
import { usePageTitle } from '../usePageTitle';

/**
 * Reviewers see only the plans assigned to them. This is a convenience for the interface:
 * the backend must refuse the same requests (403) on its own.
 */
export function StudentOnly({ title, children }: { title: string; children: ReactNode }) {
  const { me } = useSession();
  if (me.role === 'student') return <>{children}</>;
  return <Blocked title={title} />;
}

function Blocked({ title }: { title: string }) {
  usePageTitle(title);
  return (
    <>
      <header className="page-head">
        <div>
          <h1>{title}</h1>
        </div>
      </header>
      <section className="sheet blocked">
        <h2>Only the student can open this</h2>
        <p>
          Reviewers see the plans assigned to them and the passages those plans cite. A student’s project library,
          postings and drafts stay private.
        </p>
        <Link className="btn primary" to="/review">
          Open the assigned plan
        </Link>
      </section>
    </>
  );
}
