/*
 * Screen 4: review and revisions.
 * - Reviewer: sees only the plans assigned to them, comments on highlights or the whole plan,
 *   and sets a status that is feedback, not a grade or a gate.
 * - Student: picks which comments to act on, asks for a revision limited to them, compares
 *   before and after, and accepts or rejects. Nothing is saved until they accept.
 * Mock-up: docs/mockups/html/index.html#review.
 */
import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import type { CommentTarget, PlanVersion, Review, ReviewComment, RevisionChange, RevisionProposal } from '../api/types';
import { ErrorBanner } from '../components/ErrorBanner';
import { HighlightCard } from '../components/HighlightCard';
import { useToast } from '../components/toastContext';
import { plural } from '../format';
import { useSession } from '../sessionContext';
import { usePageTitle } from '../usePageTitle';
import { usePortfolio } from '../usePortfolio';
import { useResource } from '../useResource';

const messageOf = (e: unknown) => (e instanceof Error ? e.message : String(e));

const when = (iso: string) =>
  new Date(iso).toLocaleString(undefined, { weekday: 'short', month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });

export function ReviewRevisions() {
  const { me } = useSession();
  return me.role === 'reviewer' ? <ReviewerView /> : <StudentView />;
}

function targetLabel(c: ReviewComment, plan: PlanVersion['plan']): string {
  if (c.target.kind === 'plan') return 'On the whole plan';
  const id = c.target.highlight_id;
  for (const p of plan.projects) {
    const h = p.highlights.find(x => x.highlight_id === id);
    if (h) return `On ${id}: “${h.text.length > 72 ? `${h.text.slice(0, 70)}…` : h.text}” (${p.name})`;
  }
  return `On ${id}, which is no longer in the plan`;
}

function Verdict({ review, viewer }: { review: Review; viewer: 'student' | 'reviewer' }) {
  const name = viewer === 'reviewer' ? 'You' : review.reviewer.display_name;
  if (review.status === 'pending') {
    return (
      <div className="verdict">
        {viewer === 'reviewer' ? 'You have not set a status yet.' : `Waiting for ${review.reviewer.display_name} to review this plan.`}
      </div>
    );
  }
  return (
    <div className={`verdict ${review.status}`}>
      {name} marked this plan <strong>{review.status === 'ready' ? 'Ready' : 'Needs changes'}</strong>. This is feedback,
      not a grade or a gate.
    </div>
  );
}

// ------------------------------------------------------------------ student

function StudentView() {
  usePageTitle('Review and revisions');
  const { portfolio, error } = usePortfolio();
  const id = portfolio?.portfolio_id ?? null;
  const review = useResource(id && `review-${id}`, () => api.getReview(id!));
  const versions = useResource(id && `versions-${id}`, () => api.listPlanVersions(id!));

  const head = (
    <header className="page-head">
      <div>
        <h1>Review and revisions</h1>
        <p className="lede">
          Choose which comments to act on and ask for a revision. Only those parts change, and nothing is saved until you
          accept.
        </p>
      </div>
    </header>
  );
  if (error || review.error) return (<>{head}<ErrorBanner message={error || review.error} /></>);
  if (!review.data) {
    return (
      <>
        {head}
        {review.loading ? (
          <p className="hint">Loading the review…</p>
        ) : (
          <section className="sheet blocked">
            <h2>No reviewer yet</h2>
            <p>Ask for a review at the bottom of your portfolio plan. Your reviewer will see the plan and the passages it cites.</p>
            <Link className="btn primary" to="/plan">
              Open the plan
            </Link>
          </section>
        )}
      </>
    );
  }
  return (
    <>
      {head}
      <div className="review">
        <div className="review-main">
          <Verdict review={review.data} viewer="student" />
          <Revisions
            portfolioId={id!}
            review={review.data}
            onAccepted={async () => {
              await Promise.all([review.reload(), versions.reload()]);
            }}
          />
        </div>
        <aside className="sheet versions" aria-labelledby="versions-title">
          <h2 id="versions-title">Versions</h2>
          <ol>
            {(versions.data ?? []).map((v, i) => (
              <li key={v.version} className={i === 0 ? 'current' : ''}>
                <strong>Version {v.version}</strong>
                <span>{v.label}</span>
                <span>{when(v.created_at)}</span>
              </li>
            ))}
          </ol>
          <p className="note">Each version keeps what it cited, so older versions stay readable after you upload new files.</p>
        </aside>
      </div>
    </>
  );
}

function Revisions({ portfolioId, review, onAccepted }: { portfolioId: string; review: Review; onAccepted: () => Promise<void> }) {
  const toast = useToast();
  const [picked, setPicked] = useState<string[]>([]);
  const [proposal, setProposal] = useState<RevisionProposal | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const plan = review.plan.plan;
  const commentsById = new Map(review.comments.map(c => [c.comment_id, c]));

  const toggle = (commentId: string, on: boolean) => {
    setPicked(p => (on ? [...p, commentId] : p.filter(x => x !== commentId)));
    setProposal(null);
  };

  const propose = async () => {
    setBusy(true);
    setError('');
    setProposal(null);
    try {
      setProposal(await api.proposeRevision(portfolioId, picked));
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setBusy(false);
    }
  };

  const accept = async () => {
    if (!proposal) return;
    setBusy(true);
    setError('');
    try {
      const v = await api.acceptRevision(portfolioId, proposal.proposal_id);
      setProposal(null);
      setPicked([]);
      await onAccepted();
      toast(`Accepted and saved as version ${v.version}. Earlier versions are unchanged.`);
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setBusy(false);
    }
  };

  const reject = async () => {
    if (!proposal) return;
    try {
      await api.rejectRevision(portfolioId, proposal.proposal_id);
    } finally {
      setProposal(null);
      toast(`Rejected. Version ${review.plan.version} is unchanged.`);
    }
  };

  const real = proposal ? proposal.changes.filter(c => c.kind !== 'unchanged').length : 0;

  return (
    <>
      <section className="sheet" aria-labelledby="comments-title">
        <h2 id="comments-title">Comments</h2>
        {review.comments.length === 0 ? (
          <p className="note">No comments yet.</p>
        ) : (
          <ul className="comments">
            {review.comments.map(c => (
              <li key={c.comment_id} className="comment">
                <input
                  type="checkbox"
                  id={`use-${c.comment_id}`}
                  checked={picked.includes(c.comment_id)}
                  onChange={e => toggle(c.comment_id, e.target.checked)}
                />
                <label htmlFor={`use-${c.comment_id}`}>
                  <span className="comment-on">{targetLabel(c, plan)}</span>
                  <br />
                  <span className="comment-text">{c.text}</span>
                  <br />
                  <span className="comment-by">
                    {c.author_name}, {when(c.created_at)}, on version {c.plan_version}
                  </span>
                </label>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="sheet">
        <h2>Ask for a revision</h2>
        <p>
          Uses the {plural(picked.length, 'comment', 'comments')} you ticked. Locked highlights are never changed. To change
          the target role, edit the posting on <Link to="/evidence">Role and evidence</Link>.
        </p>
        <div className="actions" style={{ marginTop: 12 }}>
          <button type="button" className="btn primary" disabled={!picked.length || busy} onClick={() => void propose()}>
            Propose a revision
          </button>
        </div>
      </section>

      {busy && !proposal && (
        <p className="banner banner-busy" role="status">
          Asking the model for changes limited to the comments you picked…
        </p>
      )}
      {error && <ErrorBanner message={error} />}

      {proposal && (
        <section className="sheet proposal" aria-labelledby="proposal-title">
          <h2 id="proposal-title">Proposed revision, not saved</h2>
          <p>
            {plural(real, 'change', 'changes')} to version {proposal.base_version}. Everything else stays exactly as it is.
          </p>
          <ul className="diff">
            {proposal.changes.map((c, i) => (
              <ChangeView key={i} change={c} comment={commentsById.get(c.comment_id)} />
            ))}
          </ul>
          <ul className="checks-line">
            {proposal.checks.map(line => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <div className="actions" style={{ marginTop: 12 }}>
            <button type="button" className="btn primary" disabled={!real || busy} onClick={() => void accept()}>
              Accept and save as version {proposal.base_version + 1}
            </button>
            <button type="button" className="btn" disabled={busy} onClick={() => void reject()}>
              Reject
            </button>
          </div>
        </section>
      )}
    </>
  );
}

function ChangeView({ change, comment }: { change: RevisionChange; comment: ReviewComment | undefined }) {
  const from = comment ? (
    <p className="why-op">
      From {comment.author_name}: “{comment.text}”
    </p>
  ) : null;
  switch (change.kind) {
    case 'rewrite':
      return (
        <li>
          {from}
          <p>
            <span className="visually-hidden">Before: </span>
            <del>{change.before}</del>
          </p>
          <p>
            <span className="visually-hidden">After: </span>
            <ins>{change.after}</ins>
          </p>
          <p className="why-op">
            {change.highlight_id} keeps its citation: <code>{change.citation}</code>.
          </p>
        </li>
      );
    case 'reorder':
      return (
        <li>
          {from}
          <div className="order-pair">
            <div>
              <h4>Before</h4>
              <ol>
                {change.before.map(n => (
                  <li key={n}>{n}</li>
                ))}
              </ol>
            </div>
            <div>
              <h4>After</h4>
              <ol>
                {change.after.map(n => (
                  <li key={n}>{n}</li>
                ))}
              </ol>
            </div>
          </div>
        </li>
      );
    default:
      return (
        <li>
          {from}
          <p className="kept">Not changed: {change.reason}</p>
        </li>
      );
  }
}

// ------------------------------------------------------------------ reviewer

function ReviewerView() {
  usePageTitle('Assigned to you');
  const reviews = useResource('assigned-reviews', () => api.listAssignedReviews());
  const [openId, setOpenId] = useState<string | null>(null);
  const list = reviews.data ?? [];
  const review = list.find(r => r.review_id === openId) ?? list[0];

  if (reviews.error) {
    return (
      <>
        <header className="page-head">
          <div>
            <h1>Assigned to you</h1>
          </div>
        </header>
        <ErrorBanner message={reviews.error} />
      </>
    );
  }
  if (!review) {
    return (
      <>
        <header className="page-head">
          <div>
            <h1>Assigned to you</h1>
          </div>
        </header>
        {reviews.loading ? (
          <p className="hint">Loading…</p>
        ) : (
          <section className="sheet blocked">
            <h2>No plans assigned</h2>
            <p>When a student asks you to review a plan, it appears here.</p>
          </section>
        )}
      </>
    );
  }
  return (
    <>
      {list.length > 1 && (
        <nav className="actions" aria-label="Assigned plans">
          {list.map(r => (
            <button key={r.review_id} type="button" className="btn small" aria-pressed={r.review_id === review.review_id} onClick={() => setOpenId(r.review_id)}>
              {r.student_name}: {r.role_title}
            </button>
          ))}
        </nav>
      )}
      <ReviewPlan key={review.review_id} review={review} onChanged={reviews.reload} />
    </>
  );
}

function ReviewPlan({ review, onChanged }: { review: Review; onChanged: () => Promise<void> }) {
  usePageTitle(`Review ${review.student_name}’s plan`);
  const toast = useToast();
  const [commentingOn, setCommentingOn] = useState<string | null>(null);
  const [status, setStatus] = useState<'ready' | 'changes' | null>(review.status === 'pending' ? null : review.status);
  const plan = review.plan;
  const overall = review.comments.filter(c => c.target.kind === 'plan');
  const forHighlight = (id: string) => review.comments.filter(c => c.target.kind === 'highlight' && c.target.highlight_id === id);

  const add = async (target: CommentTarget, text: string) => {
    await api.addComment(review.review_id, target, text);
    setCommentingOn(null);
    await onChanged();
    toast(`Comment added. ${review.student_name} will see it next to the item.`);
  };

  const saveStatus = async () => {
    if (!status) return;
    try {
      await api.setReviewStatus(review.review_id, status);
      await onChanged();
      toast(`Status saved: ${status === 'ready' ? 'Ready' : 'Needs changes'}.`);
    } catch (e) {
      toast(`Not saved: ${messageOf(e)}`);
    }
  };

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Review {review.student_name}’s plan</h1>
          <p className="lede">
            For {review.role_title}, version {plan.version}. You see this plan and the passages it cites, not{' '}
            {review.student_name}’s whole project library.
          </p>
        </div>
      </header>
      <Verdict review={review} viewer="reviewer" />
      <ol className="plan-projects">
        {plan.plan.projects.map(p => (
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
            <ul className="highlights">
              {p.highlights.map(h => (
                <HighlightCard
                  key={h.highlight_id}
                  highlight={h}
                  locked={plan.locked_highlight_ids.includes(h.highlight_id)}
                  ownerName={review.student_name}
                >
                  {forHighlight(h.highlight_id).length > 0 && (
                    <ul className="hl-comments">
                      {forHighlight(h.highlight_id).map(c => (
                        <li key={c.comment_id}>
                          <strong>{c.author_name}:</strong> {c.text}
                        </li>
                      ))}
                    </ul>
                  )}
                  {commentingOn === h.highlight_id ? (
                    <CommentForm
                      label={`Your comment on ${h.highlight_id}`}
                      onSubmit={text => add({ kind: 'highlight', highlight_id: h.highlight_id }, text)}
                      onCancel={() => setCommentingOn(null)}
                    />
                  ) : (
                    <div className="hl-actions">
                      <button type="button" className="btn small" onClick={() => setCommentingOn(h.highlight_id)}>
                        Comment on {h.highlight_id}
                      </button>
                    </div>
                  )}
                </HighlightCard>
              ))}
            </ul>
          </li>
        ))}
      </ol>
      <section className="sheet">
        <h2>Comments on the whole plan</h2>
        {overall.length > 0 && (
          <ul className="hl-comments" style={{ margin: '10px 0' }}>
            {overall.map(c => (
              <li key={c.comment_id}>
                <strong>{c.author_name}:</strong> {c.text}
              </li>
            ))}
          </ul>
        )}
        <CommentForm label="Your comment on the whole plan" onSubmit={text => add({ kind: 'plan' }, text)} />
      </section>
      <section className="sheet">
        <h2>Your verdict</h2>
        <p>
          {review.student_name} decides what to change. Your status is feedback, not a grade or a gate.
        </p>
        <div className="radio-row" role="radiogroup" aria-label="Verdict">
          <label>
            <input type="radio" name="verdict" checked={status === 'ready'} onChange={() => setStatus('ready')} /> Ready
          </label>
          <label>
            <input type="radio" name="verdict" checked={status === 'changes'} onChange={() => setStatus('changes')} /> Needs
            changes
          </label>
        </div>
        <button type="button" className="btn primary" disabled={!status} onClick={() => void saveStatus()}>
          Save status
        </button>
      </section>
    </>
  );
}

function CommentForm({ label, onSubmit, onCancel }: { label: string; onSubmit: (text: string) => Promise<void>; onCancel?: () => void }) {
  const [text, setText] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      await onSubmit(text);
      setText('');
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setSaving(false);
    }
  };
  return (
    <form className="comment-form" onSubmit={e => void submit(e)}>
      <label className="field">
        {label}
        <textarea rows={3} maxLength={400} value={text} onChange={e => setText(e.target.value)} />
      </label>
      {error && (
        <p className="missing" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="btn small primary" disabled={saving || !text.trim()}>
          Add comment
        </button>
        {onCancel && (
          <button type="button" className="btn small" onClick={onCancel}>
            Cancel
          </button>
        )}
      </div>
    </form>
  );
}
