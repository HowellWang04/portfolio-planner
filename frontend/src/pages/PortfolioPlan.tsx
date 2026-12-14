/*
 * Screen 3: the portfolio plan. Ranked projects, each highlight beside the passage it cites,
 * the five coverage states, what was dropped and why, and the student's controls: confirm a
 * flagged highlight (one at a time, no "confirm all"), edit, lock, regenerate, ask for a review.
 * Mock-up: docs/mockups/html/index.html#plan. Rules: docs/spec.md, "What the application must
 * do with a plan".
 */
import { useEffect, useEffectEvent, useRef, useState, type FormEvent } from 'react';
import { Link, useLocation, useNavigate } from 'react-router-dom';
import { api, demo, type DemoOutcome } from '../api/client';
import { ApiError } from '../api/errors';
import type { Highlight, PlanVersion, Portfolio, PortfolioPlan as Plan, Review } from '../api/types';
import { CoverageStrip } from '../components/Coverage';
import { EvidenceChip } from '../components/Chip';
import { ErrorBanner } from '../components/ErrorBanner';
import { HighlightCard } from '../components/HighlightCard';
import { useToast } from '../components/toastContext';
import { plural } from '../format';
import { usePageTitle } from '../usePageTitle';
import { usePortfolio } from '../usePortfolio';
import { useResource } from '../useResource';

const messageOf = (e: unknown) => (e instanceof Error ? e.message : String(e));

export function PortfolioPlan() {
  usePageTitle('Portfolio plan');
  const { portfolio, error: portfolioError, loading: portfolioLoading } = usePortfolio();
  const id = portfolio?.portfolio_id ?? null;
  const plan = useResource(id && `plan-${id}`, () => api.getPlan(id!));
  const [busy, setBusy] = useState(false);
  // `retry` is for a model or network failure; any other refusal needs a change first.
  const [generateError, setGenerateError] = useState<{ message: string; retry: boolean } | null>(null);
  const toast = useToast();
  const location = useLocation();
  const navigate = useNavigate();
  const started = useRef(false);

  const generate = async () => {
    if (!id || busy) return;
    setBusy(true);
    setGenerateError(null);
    try {
      const version = await api.generatePlan(id);
      await plan.reload();
      toast(`Saved as version ${version.version}. Locked highlights were kept.`);
    } catch (e) {
      const retry = !(e instanceof ApiError) || [0, 502, 503, 504].includes(e.status);
      setGenerateError({ message: messageOf(e), retry });
    } finally {
      setBusy(false);
    }
  };

  // "Generate portfolio plan" on screen 2 sends the student here to watch it happen.
  const wantsGenerate = (location.state as { generate?: boolean } | null)?.generate === true;
  const startRequested = useEffectEvent(() => {
    navigate('.', { replace: true, state: null });
    void generate();
  });
  useEffect(() => {
    if (!wantsGenerate || !id || started.current) return;
    started.current = true;
    startRequested();
  }, [wantsGenerate, id]);

  if (portfolioError) return <ErrorBanner message={portfolioError} />;
  if (portfolioLoading && !portfolio) return <p className="hint">Loading your portfolio…</p>;
  if (!portfolio) return <NoPortfolio />;

  const version = plan.data;
  return (
    <>
      <header className="page-head">
        <div>
          <h1>Portfolio plan</h1>
          <p className="lede">
            {version
              ? `Version ${version.version}, up to ${version.plan.limits.max_projects} projects with ${version.plan.limits.max_highlights_per_project} highlights each. Every highlight cites a passage from your own material, shown beside it.`
              : 'Every highlight will cite a passage from your own material.'}
          </p>
        </div>
        <div className="head-actions">
          <button type="button" className="btn" onClick={() => void generate()} disabled={busy || plan.loading}>
            {version ? 'Regenerate unlocked highlights' : 'Generate the plan'}
          </button>
        </div>
      </header>

      {busy && (
        <p className="banner banner-busy" role="status">
          Planning with your confirmed requirements and retrieved passages. Locked highlights stay as they are…
        </p>
      )}
      {generateError?.retry && (
        <ErrorBanner message={generateError.message}>
          <button type="button" className="btn small" onClick={() => void generate()}>
            Try again
          </button>
          <button type="button" className="btn small" onClick={() => setGenerateError(null)}>
            Keep editing by hand
          </button>
        </ErrorBanner>
      )}
      {generateError && !generateError.retry && (
        <ErrorBanner message={generateError.message}>
          <Link className="btn small" to="/evidence">
            Change the requirements or limits
          </Link>
        </ErrorBanner>
      )}
      {plan.error && <ErrorBanner message={plan.error} />}

      {plan.loading && !version && <p className="hint">Loading the plan…</p>}
      {!plan.loading && !version && !busy && (
        <section className="sheet blocked">
          <h2>No plan yet</h2>
          <p>Confirm the requirements of your posting, then generate the plan.</p>
          <Link className="btn primary" to="/evidence">
            Check the requirements
          </Link>
        </section>
      )}

      {version && (
        <PlanBody
          portfolio={portfolio}
          version={version}
          onChanged={async (next, message) => {
            await plan.reload();
            toast(message ?? `Saved as version ${next.version}.`);
          }}
        />
      )}

      {demo && <DemoOutcomes />}
    </>
  );
}

function NoPortfolio() {
  return (
    <>
      <header className="page-head">
        <div>
          <h1>Portfolio plan</h1>
        </div>
      </header>
      <section className="sheet blocked">
        <h2>Start with a job posting</h2>
        <p>A plan is made for one target role. Paste its posting and check the requirements first.</p>
        <Link className="btn primary" to="/evidence">
          Paste a posting
        </Link>
      </section>
    </>
  );
}

function PlanBody({
  portfolio,
  version,
  onChanged,
}: {
  portfolio: Portfolio;
  version: PlanVersion;
  onChanged: (next: PlanVersion, message?: string) => Promise<void>;
}) {
  const plan = version.plan;
  const waiting = plan.projects.flatMap(p => p.highlights).filter(h => h.needs_review);
  const otherNotices = plan.notices.filter(n => n.code !== 'NEEDS_REVIEW' && n.code !== 'HIGHLIGHTS_DROPPED');

  return (
    <>
      <Checks plan={plan} />

      {waiting.length > 0 && (
        <section className="banner" aria-labelledby="waiting-title">
          <h2 id="waiting-title">{plural(waiting.length, 'highlight waits', 'highlights wait')} for you</h2>
          <p>
            Code could not tell whether {waiting.map(h => h.highlight_id).join(', ')} really{' '}
            {waiting.length === 1 ? 'shows' : 'show'} the requirement it names. Read the source beside it. Until you
            confirm it, it does not count as support, and your reviewer sees it as not confirmed.
          </p>
        </section>
      )}

      <CoverageStrip rows={plan.coverage} />

      {otherNotices.length > 0 && (
        <ul className="plan-meta" aria-label="Notes on this plan">
          {otherNotices.map(n => (
            <li key={n.code}>{n.message}</li>
          ))}
        </ul>
      )}

      <ol className="plan-projects">
        {plan.projects.map(p => (
          <li key={p.project_id} className="plan-project">
            <div className="pp-head">
              <span className="pp-rank" aria-label={`Position ${p.position}`}>
                {p.position}
              </span>
              <div>
                <h2>{p.name}</h2>
                <p className="angle">Angle: {p.angle}</p>
              </div>
            </div>
            {p.facts.length > 0 && (
              <ul className="stack" aria-label={`Facts read by code for ${p.name}`}>
                {p.facts.map(f => (
                  <li key={f.fact_id}>
                    <EvidenceChip label={f.evidence_label} /> {f.text}
                  </li>
                ))}
              </ul>
            )}
            <ul className="highlights">
              {p.highlights.map(h => (
                <HighlightCard key={h.highlight_id} highlight={h} locked={version.locked_highlight_ids.includes(h.highlight_id)}>
                  <HighlightActions
                    portfolioId={portfolio.portfolio_id}
                    highlight={h}
                    locked={version.locked_highlight_ids.includes(h.highlight_id)}
                    maxChars={plan.limits.max_highlight_chars}
                    onChanged={onChanged}
                  />
                </HighlightCard>
              ))}
            </ul>
          </li>
        ))}
      </ol>

      {plan.excluded_projects.length > 0 && (
        <section className="sheet excluded">
          <h2>Not included</h2>
          <ul>
            {plan.excluded_projects.map(e => (
              <li key={e.project_id}>
                <strong>{e.name}.</strong> {e.reason}{' '}
                {e.code === 'NO_OWN_PART_MARKED' && (
                  <Link to={`/projects?project=${encodeURIComponent(e.project_id)}`}>Mark your part</Link>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <AskForReview portfolioId={portfolio.portfolio_id} />
    </>
  );
}

/** What the model proposed, what code accepted, and what it dropped and why. */
function Checks({ plan }: { plan: Plan }) {
  const last = plan.run.attempts[plan.run.attempts.length - 1];
  const dropped = plan.rejected_highlights;
  const names = new Map(plan.projects.map(p => [p.project_id, p.name]));
  return (
    <section className="banner checks">
      <p>
        <strong>
          {last
            ? `The model proposed ${plural(last.proposed, 'highlight', 'highlights')}. ${last.accepted} passed the checks and ${dropped.length} ${dropped.length === 1 ? 'was' : 'were'} dropped.`
            : 'No model call was needed for this plan.'}
        </strong>{' '}
        The checks confirm that each citation opens your own source, that the quote matches it and that every number
        appears in it. They cannot prove meaning, so read each source passage too.
      </p>
      {dropped.length > 0 && (
        <details>
          <summary>Show the {plural(dropped.length, 'dropped highlight', 'dropped highlights')}</summary>
          <ul className="dropped">
            {dropped.map((d, i) => (
              <li key={i}>
                <s>{d.text}</s>
                <span>
                  {names.get(d.project_id) ? `${names.get(d.project_id)}: ` : ''}
                  {d.issues.map(x => x.message).join(' ')}
                </span>
              </li>
            ))}
          </ul>
        </details>
      )}
      <p className="hint">
        {plan.run.real_model ? `Model ${plan.run.generation_model}` : 'Offline stand-in, not a real model'}, prompt{' '}
        {plan.run.prompt_version}.
      </p>
    </section>
  );
}

function HighlightActions({
  portfolioId,
  highlight: h,
  locked,
  maxChars,
  onChanged,
}: {
  portfolioId: string;
  highlight: Highlight;
  locked: boolean;
  maxChars: number;
  onChanged: (next: PlanVersion, message?: string) => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(h.text);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const run = async (action: () => Promise<PlanVersion>, message: (v: PlanVersion) => string) => {
    setSaving(true);
    setError('');
    try {
      const next = await action();
      setEditing(false);
      await onChanged(next, message(next));
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setSaving(false);
    }
  };

  if (editing) {
    const save = (event: FormEvent) => {
      event.preventDefault();
      void run(
        () => api.editHighlight(portfolioId, h.highlight_id, draft),
        v => `Saved as version ${v.version}. Code checked the numbers; read the source to check the meaning.`,
      );
    };
    return (
      <form className="hl-edit" onSubmit={save}>
        <label className="field">
          Edit {h.highlight_id}
          <textarea rows={3} maxLength={maxChars} value={draft} onChange={e => setDraft(e.target.value)} autoFocus />
        </label>
        <p className="hint">
          When you save, code checks every number against the cited passage. It cannot confirm meaning, so an edited
          highlight waits for your review again.
        </p>
        {error && (
          <p className="missing" role="alert">
            {error}
          </p>
        )}
        <div className="actions">
          <button type="submit" className="btn small primary" disabled={saving}>
            Save highlight
          </button>
          <button
            type="button"
            className="btn small"
            onClick={() => {
              setEditing(false);
              setDraft(h.text);
              setError('');
            }}
          >
            Cancel
          </button>
        </div>
      </form>
    );
  }

  return (
    <>
      <div className="hl-actions">
        {h.needs_review && (
          <button
            type="button"
            className="btn small primary"
            disabled={saving}
            onClick={() =>
              void run(
                () => api.confirmHighlight(portfolioId, h.highlight_id),
                v => `Confirmed ${h.highlight_id}. Saved as version ${v.version}.`,
              )
            }
          >
            I read the source: confirm {h.highlight_id}
          </button>
        )}
        <button
          type="button"
          className="btn small"
          disabled={locked || saving}
          title={locked ? 'Unlock to edit' : undefined}
          onClick={() => {
            setDraft(h.text);
            setEditing(true);
          }}
        >
          Edit
        </button>
        <button
          type="button"
          className="btn small"
          aria-pressed={locked}
          disabled={saving}
          onClick={() =>
            void run(
              () => api.lockHighlight(portfolioId, h.highlight_id, !locked),
              () =>
                locked
                  ? `Unlocked ${h.highlight_id}. Regeneration may replace it.`
                  : `Locked ${h.highlight_id}. Regeneration and revisions will not change it.`,
            )
          }
        >
          {locked ? 'Locked' : 'Lock'}
        </button>
      </div>
      {error && (
        <p className="missing" role="alert">
          {error}
        </p>
      )}
    </>
  );
}

function AskForReview({ portfolioId }: { portfolioId: string }) {
  const toast = useToast();
  const reviewers = useResource('reviewers', () => api.listReviewers());
  const review = useResource(`review-${portfolioId}`, () => api.getReview(portfolioId));
  const [picked, setPicked] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const current: Review | null | undefined = review.data;
  const choice = picked || current?.reviewer.user_id || reviewers.data?.[0]?.user_id || '';

  const assign = async () => {
    setSaving(true);
    setError('');
    try {
      const r = await api.requestReview(portfolioId, choice);
      await review.reload();
      toast(`Sent to ${r.reviewer.display_name}.`);
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="sheet">
      <h2>Ask for a review</h2>
      <p>Your reviewer sees this plan and the passages it cites. They do not see the rest of your library.</p>
      <div className="assign-row">
        <label className="field">
          Reviewer
          <select value={choice} onChange={e => setPicked(e.target.value)} disabled={!reviewers.data}>
            {(reviewers.data ?? []).map(r => (
              <option key={r.user_id} value={r.user_id}>
                {r.display_name}, {r.title}
              </option>
            ))}
          </select>
        </label>
        <button type="button" className="btn primary" disabled={!choice || saving} onClick={() => void assign()}>
          {current ? 'Send again' : 'Send for review'}
        </button>
        {current && (
          <Link className="btn" to="/review">
            Open the review
          </Link>
        )}
      </div>
      {current && (
        <p className="note">
          Assigned to {current.reviewer.display_name}, {current.reviewer.title}.
        </p>
      )}
      {error && (
        <p className="missing" role="alert">
          {error}
        </p>
      )}
    </section>
  );
}

const OUTCOMES: [DemoOutcome, string][] = [
  ['normal', 'Answers normally'],
  ['timeout', 'Times out'],
  ['invalid', 'Returns output that fails the format check'],
];

/** Demo only: choose how the stand-in model behaves, to show failure handling. */
function DemoOutcomes() {
  const [outcome, setOutcome] = useState<DemoOutcome>(() => demo?.getNextOutcome() ?? 'normal');
  return (
    <details className="scenarios">
      <summary>Demo: what the model does next</summary>
      <fieldset>
        <legend className="hint">Applies to the next generation or revision. Demo data only.</legend>
        {OUTCOMES.map(([value, label]) => (
          <label key={value}>
            <input
              type="radio"
              name="demo-outcome"
              value={value}
              checked={outcome === value}
              onChange={() => {
                demo?.setNextOutcome(value);
                setOutcome(value);
              }}
            />
            {label}
          </label>
        ))}
      </fieldset>
    </details>
  );
}
