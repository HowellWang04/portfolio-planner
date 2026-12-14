import { useEffect, useRef } from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { api } from '../api/client';
import { useSession } from '../sessionContext';
import { usePortfolioChanges } from '../usePortfolio';
import { useResource } from '../useResource';
import { useToast } from './toastContext';

const STEPS = [
  { path: '/projects', name: 'Project library', studentOnly: true },
  { path: '/evidence', name: 'Role and evidence', studentOnly: true },
  { path: '/plan', name: 'Portfolio plan', studentOnly: true },
  { path: '/review', name: 'Review and revisions', studentOnly: false },
] as const;

export function Layout() {
  const { me, generation, previewAs, resetDemo, signOut } = useSession();
  const toast = useToast();
  const { pathname } = useLocation();
  const mainRef = useRef<HTMLElement>(null);
  const firstRender = useRef(true);
  const reviewer = me.role === 'reviewer';
  const portfolioChanges = usePortfolioChanges();
  const portfolios = useResource(reviewer ? null : `topbar-${generation}-${portfolioChanges}`, () => api.listPortfolios());
  const portfolio = portfolios.data?.[0];

  // After moving to another step, put keyboard focus on its heading, as a page load would.
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    const heading = mainRef.current?.querySelector('h1');
    if (heading) {
      heading.setAttribute('tabindex', '-1');
      heading.focus({ preventScroll: true });
    }
    window.scrollTo?.(0, 0);
  }, [pathname]);

  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <div className="shell">
        <aside className="rail">
          <Link className="brand" to={reviewer ? '/review' : '/projects'}>
            <svg className="brand-mark" viewBox="0 0 28 28" aria-hidden="true">
              <rect x="3" y="11" width="22" height="8" rx="3" className="brand-swipe" />
              <path d="M6 9h16M6 15h12M6 21h14" className="brand-lines" />
            </svg>
            <span>Portfolio Planner</span>
          </Link>
          <div className="rail-who">
            <p>
              Signed in as <strong>{me.display_name}</strong>, {me.title}
            </p>
            {signOut && (
              <button
                type="button"
                className="link-button"
                onClick={() =>
                  signOut().catch((e: unknown) =>
                    toast(`Could not sign out: ${e instanceof Error ? e.message : String(e)} You are still signed in.`),
                  )
                }
              >
                Sign out
              </button>
            )}
          </div>
          <nav className="steps" aria-label="Workflow steps">
            {STEPS.map((step, i) => {
              const closed = reviewer && step.studentOnly;
              return (
                <NavLink key={step.path} to={step.path} className={closed ? 'is-closed' : undefined}>
                  <span className="step-n">{i + 1}</span>
                  <span className="step-text">
                    <span className="step-name">{step.name}</span>
                    <span className="step-status">{closed ? 'Student only' : ''}</span>
                  </span>
                </NavLink>
              );
            })}
          </nav>
          {resetDemo && (
            <div className="rail-foot">
              <p>Demo data. Nothing is sent to a model or a server.</p>
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  resetDemo();
                  toast('The demo data is back to its starting state.');
                }}
              >
                Reset the demo data
              </button>
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  resetDemo({ noPortfolio: true });
                  toast('Riley now has no portfolio, as on a first visit. The projects are still there.');
                }}
              >
                Start without a portfolio
              </button>
            </div>
          )}
        </aside>
        <div className="stage">
          {/* A reviewer has no target role, and http mode has no "Preview as": then the bar is empty. */}
          {(!reviewer || previewAs) && (
            <header className="topbar">
              <p className="target">
                {portfolio && (
                  <>
                    Target role: <strong>{portfolio.role_title}</strong>
                  </>
                )}
              </p>
              {previewAs && (
                <div className="role-switch" role="group" aria-label="Preview the demo as">
                  <span className="role-label">Preview as</span>
                  {(['student', 'reviewer'] as const).map(role => (
                    <button
                      key={role}
                      type="button"
                      aria-pressed={me.role === role}
                      onClick={() => {
                        if (me.role === role) return;
                        previewAs(role);
                        toast(role === 'reviewer' ? 'Previewing as Morgan, the reviewer.' : 'Previewing as Riley, the student.');
                      }}
                    >
                      {role === 'student' ? 'Student' : 'Reviewer'}
                    </button>
                  ))}
                </div>
              )}
            </header>
          )}
          <main id="main" tabIndex={-1} ref={mainRef}>
            {/* A new generation (role switch, reset) remounts the page so it loads fresh data. */}
            <Outlet key={generation} />
          </main>
        </div>
      </div>
    </>
  );
}
