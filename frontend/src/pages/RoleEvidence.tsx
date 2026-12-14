/*
 * Screen 2: role and evidence. The student pastes a posting, checks every requirement the model
 * pulled out of it (nothing is confirmed for them), and reads the passages retrieved for each one.
 * Mock-up: docs/mockups/html/index.html#evidence.
 */
import { useState, type FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { api } from '../api/client';
import type {
  EvidenceReport,
  Portfolio,
  PortfolioLimits,
  Requirement,
  RequirementChange,
  RequirementEvidence,
  RequirementPriority,
} from '../api/types';
import { Chip, EvidenceChip } from '../components/Chip';
import { ErrorBanner } from '../components/ErrorBanner';
import { Slip } from '../components/Slip';
import { useToast } from '../components/toastContext';
import { location, plural } from '../format';
import { usePageTitle } from '../usePageTitle';
import { usePortfolio } from '../usePortfolio';
import { useResource } from '../useResource';

const messageOf = (e: unknown) => (e instanceof Error ? e.message : String(e));

export function RoleEvidence() {
  usePageTitle('Role and evidence');
  const portfolios = usePortfolio();
  const portfolio = portfolios.portfolio;

  if (portfolios.error) return <ErrorBanner message={portfolios.error} />;
  if (!portfolio) {
    if (portfolios.loading) {
      return (
        <>
          <Head />
          <p className="hint">Loading your portfolio…</p>
        </>
      );
    }
    return <StartPortfolio onCreated={portfolios.reload} />;
  }
  // Keyed so that switching portfolios starts from that portfolio's saved posting.
  return <Workspace key={portfolio.portfolio_id} initial={portfolio} onSaved={portfolios.reload} />;
}

function Head() {
  return (
    <header className="page-head">
      <div>
        <h1>Role and evidence</h1>
        <p className="lede">
          Paste a job posting and check the requirements pulled out of it. Then see which passages in your own
          projects support each one.
        </p>
      </div>
    </header>
  );
}

/** The posting and the limits: the same form whether or not the portfolio exists yet. */
function PostingForm({
  posting,
  limits,
  onPosting,
  onLimits,
  onExtract,
  disabled,
}: {
  posting: string;
  limits: PortfolioLimits;
  onPosting: (posting: string) => void;
  onLimits: (update: (limits: PortfolioLimits) => PortfolioLimits) => void;
  onExtract: () => void;
  disabled: boolean;
}) {
  return (
    <section className="sheet">
      <div className="posting-grid">
        <label className="field">
          Job posting
          <textarea rows={10} value={posting} onChange={e => onPosting(e.target.value)} maxLength={20000} />
        </label>
        <div className="limits">
          <label className="field">
            Most projects to show
            <input
              type="number"
              min={1}
              max={8}
              value={limits.max_projects}
              onChange={e => onLimits(l => ({ ...l, max_projects: Math.round(Number(e.target.value)) }))}
            />
          </label>
          <label className="field">
            Most highlights per project
            <input
              type="number"
              min={1}
              max={8}
              value={limits.max_highlights_per_project}
              onChange={e => onLimits(l => ({ ...l, max_highlights_per_project: Math.round(Number(e.target.value)) }))}
            />
          </label>
          <button type="button" className="btn primary" onClick={onExtract} disabled={disabled || !posting.trim()}>
            Extract requirements
          </button>
          <p className="hint">The posting is only the question. It is never used as evidence about you.</p>
        </div>
      </div>
    </section>
  );
}

/** Defaults for a new portfolio, as in domain.py PlanLimits. */
const NEW_LIMITS: PortfolioLimits = { max_projects: 4, max_highlights_per_project: 5 };

/**
 * A student with no portfolio yet: paste the first posting. The portfolio is created on the
 * first "Extract requirements"; if extraction then fails, the next try reuses it.
 */
function StartPortfolio({ onCreated }: { onCreated: () => Promise<void> }) {
  const toast = useToast();
  const [posting, setPosting] = useState('');
  const [limits, setLimits] = useState<PortfolioLimits>(NEW_LIMITS);
  const [createdId, setCreatedId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const start = async () => {
    setBusy(true);
    setError('');
    try {
      let id = createdId;
      if (id) await api.updatePortfolio(id, { posting, limits });
      else {
        id = (await api.createPortfolio({ posting, limits })).portfolio_id;
        setCreatedId(id);
      }
      const extracted = await api.extractRequirements(id);
      toast(`${plural(extracted.requirements.length, 'requirement', 'requirements')} extracted. Confirm, edit or dismiss each one.`);
      await onCreated();
    } catch (e) {
      setError(messageOf(e));
      setBusy(false);
    }
  };

  return (
    <>
      <Head />
      <section className="sheet blocked">
        <h2>Start with the job you are applying for</h2>
        <p>
          Paste its posting below. Requirements are pulled out of it for you to check one by one, and nothing counts
          until you confirm it.
        </p>
      </section>
      <PostingForm
        posting={posting}
        limits={limits}
        onPosting={setPosting}
        onLimits={setLimits}
        onExtract={() => void start()}
        disabled={busy}
      />
      {busy && (
        <p className="banner banner-busy" role="status">
          Reading the posting and listing its requirements…
        </p>
      )}
      {error && <ErrorBanner message={error} />}
    </>
  );
}

/** Which requirement rows are in which state, from the evidence the backend retrieved. */
function evidenceState(r: Requirement, item: RequirementEvidence | undefined, failed: boolean) {
  if (r.status === 'not_applicable') return 'na' as const;
  if (r.status === 'unconfirmed') return 'unconfirmed' as const;
  // A requirement added or reworded a moment ago has not been retrieved for yet; that is not a gap.
  // If retrieval failed, it is not on its way either: the banner above says why.
  if (!item) return failed ? ('unavailable' as const) : ('pending' as const);
  if (!item.passages.length) return 'gap' as const;
  if (item.passages.every(p => p.weak)) return 'weak' as const;
  return 'found' as const;
}

function Workspace({ initial, onSaved }: { initial: Portfolio; onSaved: () => Promise<void> }) {
  const toast = useToast();
  const navigate = useNavigate();
  const id = initial.portfolio_id;
  const [portfolio, setPortfolio] = useState(initial);
  const [posting, setPosting] = useState(initial.posting);
  const [limits, setLimits] = useState<PortfolioLimits>(initial.limits);
  const [selected, setSelected] = useState<string | null>(initial.requirements[0]?.requirement_id ?? null);
  const [busy, setBusy] = useState<'' | 'extract' | 'save'>('');
  const [error, setError] = useState('');
  const evidence = useResource(`evidence-${id}`, () => api.getEvidence(id));
  const projects = useResource('projects', () => api.listProjects());
  const names = new Map((projects.data ?? []).map(p => [p.project_id, p.name]));

  const requirements = portfolio.requirements;
  const items = new Map((evidence.data?.items ?? []).map(i => [i.requirement.requirement_id, i]));
  const states = requirements.map(r => evidenceState(r, items.get(r.requirement_id), Boolean(evidence.error)));
  const unconfirmed = states.filter(s => s === 'unconfirmed').length;
  const gaps = states.filter(s => s === 'gap' || s === 'weak').length;
  const found = states.filter(s => s === 'found').length;
  const na = states.filter(s => s === 'na').length;
  const confirmed = requirements.filter(r => r.status === 'confirmed').length;
  const draftChanged = posting !== portfolio.posting || limits.max_projects !== portfolio.limits.max_projects || limits.max_highlights_per_project !== portfolio.limits.max_highlights_per_project;

  const saveDraft = async () => {
    if (!draftChanged) return portfolio;
    const saved = await api.updatePortfolio(id, { posting, limits });
    setPortfolio(saved);
    return saved;
  };

  const extract = async () => {
    setBusy('extract');
    setError('');
    try {
      await saveDraft();
      const next = await api.extractRequirements(id);
      setPortfolio(next);
      setSelected(next.requirements[0]?.requirement_id ?? null);
      await Promise.all([evidence.reload(), onSaved()]);
      toast(`${plural(next.requirements.length, 'requirement', 'requirements')} extracted. Confirm, edit or dismiss each one.`);
    } catch (e) {
      setError(messageOf(e));
    } finally {
      setBusy('');
    }
  };

  const change = async (r: Requirement, update: RequirementChange) => {
    setError('');
    try {
      const next = await api.changeRequirement(id, r.requirement_id, update);
      setPortfolio(p => ({ ...p, requirements: p.requirements.map(x => (x.requirement_id === next.requirement_id ? next : x)) }));
      setSelected(next.requirement_id);
      // Editing a requirement runs retrieval again for its new wording.
      if (update.text !== undefined || update.status) await evidence.reload();
    } catch (e) {
      setError(messageOf(e));
    }
  };

  const add = async (text: string, priority: RequirementPriority) => {
    const r = await api.addRequirement(id, { text, priority });
    setPortfolio(p => ({ ...p, requirements: [...p.requirements, r] }));
    setSelected(r.requirement_id);
    await evidence.reload();
  };

  const generate = async () => {
    setBusy('save');
    setError('');
    try {
      await saveDraft();
      navigate('/plan', { state: { generate: true } });
    } catch (e) {
      setError(messageOf(e));
      setBusy('');
    }
  };

  const current = requirements.find(r => r.requirement_id === selected) ?? null;

  return (
    <>
      <Head />
      <PostingForm
        posting={posting}
        limits={limits}
        onPosting={setPosting}
        onLimits={setLimits}
        onExtract={() => void extract()}
        disabled={busy !== ''}
      />

      {busy === 'extract' && (
        <p className="banner banner-busy" role="status">
          Reading the posting and listing its requirements…
        </p>
      )}
      {error && <ErrorBanner message={error} />}
      {/* The same failure can reach both, as when the AI service is down: say it once. */}
      {evidence.error && evidence.error !== error && <ErrorBanner message={evidence.error} />}

      {portfolio.rejected_requirements.length > 0 && (
        <details className="sheet">
          <summary>{plural(portfolio.rejected_requirements.length, 'line was', 'lines were')} left out of the list</summary>
          <ul className="dropped">
            {portfolio.rejected_requirements.map((r, i) => (
              <li key={i}>
                <s>{r.text}</s>
                <span>{r.issues.map(x => x.message).join(' ')}</span>
              </li>
            ))}
          </ul>
        </details>
      )}

      <div className="evidence">
        <section className="req-list" aria-labelledby="req-title">
          <div className="section-head">
            <h2 id="req-title">Requirements</h2>
            <p>
              {found} with evidence, {plural(gaps, 'open gap', 'open gaps')}, {na} not applicable
              {unconfirmed ? `, ${unconfirmed} to check` : ''}.
            </p>
          </div>
          <ol>
            {requirements.map((r, i) => (
              <RequirementRow
                key={r.requirement_id}
                requirement={r}
                state={states[i]}
                passages={items.get(r.requirement_id)?.passages.length ?? 0}
                current={r.requirement_id === selected}
                onSelect={() => setSelected(r.requirement_id)}
                onChange={update => change(r, update)}
              />
            ))}
          </ol>
          <AddRequirement onAdd={add} />
        </section>
        <section className="sheet evidence-panel" aria-live="polite" aria-label="Evidence">
          {current ? (
            <EvidencePanel
              requirement={current}
              item={items.get(current.requirement_id)}
              report={evidence.data}
              loading={evidence.loading}
              names={names}
              projectCount={projects.data?.length ?? 0}
              onNotApplicable={() => change(current, { status: current.status === 'not_applicable' ? 'unconfirmed' : 'not_applicable' })}
            />
          ) : (
            <p className="hint">Extract requirements, then choose one to see its evidence.</p>
          )}
        </section>
      </div>

      <div className="next-bar">
        <p>
          {unconfirmed
            ? `${plural(unconfirmed, 'requirement still needs', 'requirements still need')} your check before planning.`
            : confirmed
              ? 'Every requirement is checked.'
              : 'Confirm at least one requirement to plan.'}
        </p>
        <button
          type="button"
          className="btn primary"
          onClick={() => void generate()}
          disabled={unconfirmed > 0 || confirmed === 0 || busy !== ''}
        >
          Generate portfolio plan
        </button>
      </div>
      <p className="hint">
        Already have a plan? <Link to="/plan">Open it</Link> without generating a new version.
      </p>
    </>
  );
}

function RequirementRow({
  requirement: r,
  state,
  passages,
  current,
  onSelect,
  onChange,
}: {
  requirement: Requirement;
  state: ReturnType<typeof evidenceState>;
  passages: number;
  current: boolean;
  onSelect: () => void;
  onChange: (update: RequirementChange) => Promise<void>;
}) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(r.text);
  const status = r.status === 'not_applicable' ? 'na' : r.status;

  let sub: string;
  if (state === 'na') sub = 'Not applicable to this portfolio';
  else if (state === 'unconfirmed') sub = r.shown_by_projects ? 'Check this requirement' : 'Projects usually cannot show this; consider marking it not applicable';
  else if (state === 'pending') sub = 'Retrieving passages…';
  else if (state === 'unavailable') sub = 'Passages could not be retrieved';
  else if (state === 'gap') sub = 'No supporting evidence retrieved';
  else if (state === 'weak') sub = 'Only weak matches';
  else sub = `${plural(passages, 'passage', 'passages')} retrieved`;
  if (r.edited && state !== 'na') sub += r.posting_quote ? '. Edited by you' : '. Added by you';

  const save = async (event: FormEvent) => {
    event.preventDefault();
    await onChange({ text });
    setEditing(false);
  };

  return (
    <li className={`req is-${status}`} aria-current={current}>
      <button type="button" className="req-pick" onClick={onSelect}>
        <span className="req-tag">{r.requirement_id}</span>
        <strong>{r.text}</strong>
        <span className="req-sub">
          {r.priority === 'required' ? 'Required' : 'Preferred'}.{' '}
          <span className={state === 'gap' || state === 'weak' ? 'gap' : undefined}>{sub}</span>
        </span>
        {r.looks_like_instruction && (
          <span className="req-warn">Reads like an instruction to an AI, not a job requirement. It is never confirmed for you.</span>
        )}
      </button>
      {editing ? (
        <form className="req-edit" onSubmit={e => void save(e)}>
          <input
            value={text}
            onChange={e => setText(e.target.value)}
            maxLength={200}
            aria-label={`Text of ${r.requirement_id}`}
            autoFocus
            onKeyDown={e => {
              if (e.key === 'Escape') {
                setEditing(false);
                setText(r.text);
              }
            }}
          />
          <button type="submit" className="btn small primary">
            Save
          </button>
          <button type="button" className="btn small" onClick={() => setEditing(false)}>
            Cancel
          </button>
        </form>
      ) : (
        <div className="req-actions">
          <button
            type="button"
            className="btn small"
            aria-pressed={r.status === 'confirmed'}
            onClick={() => void onChange({ status: r.status === 'confirmed' ? 'unconfirmed' : 'confirmed' })}
          >
            {r.status === 'confirmed' ? 'Confirmed' : `Confirm ${r.requirement_id}`}
          </button>
          <button
            type="button"
            className="btn small"
            aria-pressed={r.status === 'not_applicable'}
            onClick={() => void onChange({ status: r.status === 'not_applicable' ? 'unconfirmed' : 'not_applicable' })}
          >
            Not applicable
          </button>
          <button
            type="button"
            className="btn small"
            onClick={() => {
              setText(r.text);
              setEditing(true);
            }}
          >
            Edit
          </button>
        </div>
      )}
    </li>
  );
}

function AddRequirement({ onAdd }: { onAdd: (text: string, priority: RequirementPriority) => Promise<void> }) {
  const [open, setOpen] = useState(false);
  const [text, setText] = useState('');
  const [priority, setPriority] = useState<RequirementPriority>('required');
  const [error, setError] = useState('');

  if (!open) {
    return (
      <button type="button" className="btn ghost" onClick={() => setOpen(true)}>
        Add a requirement
      </button>
    );
  }
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setError('');
    try {
      await onAdd(text, priority);
      setText('');
      setOpen(false);
    } catch (e) {
      setError(messageOf(e));
    }
  };
  return (
    <form onSubmit={e => void submit(e)} aria-label="Add a requirement">
      <div className="add-req">
        <input value={text} onChange={e => setText(e.target.value)} maxLength={200} aria-label="New requirement" autoFocus required />
        <select value={priority} onChange={e => setPriority(e.target.value as RequirementPriority)} aria-label="Priority">
          <option value="required">Required</option>
          <option value="preferred">Preferred</option>
        </select>
        <button type="submit" className="btn small primary">
          Add
        </button>
      </div>
      {error && (
        <p className="missing" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}

function EvidencePanel({
  requirement: r,
  item,
  report,
  loading,
  names,
  projectCount,
  onNotApplicable,
}: {
  requirement: Requirement;
  item: RequirementEvidence | undefined;
  report: EvidenceReport | undefined;
  loading: boolean;
  names: Map<string, string>;
  projectCount: number;
  onNotApplicable: () => Promise<void>;
}) {
  const head = (
    <header className="panel-head">
      <h2>
        <span className="req-tag">{r.requirement_id}</span> {r.text}
      </h2>
      {r.posting_quote && (
        <p className="hint">
          From the posting: “{r.posting_quote}”
        </p>
      )}
    </header>
  );

  if (r.status === 'not_applicable') {
    return (
      <>
        {head}
        <div className="gap-block">
          <h3>Not applicable to this portfolio</h3>
          <p>It will not be used for planning and will not be listed as a gap.</p>
          <div className="gap-actions">
            <button type="button" className="btn" onClick={() => void onNotApplicable()}>
              Use it again
            </button>
          </div>
        </div>
      </>
    );
  }
  if (!item) {
    return (
      <>
        {head}
        <p className="hint">{loading ? 'Retrieving passages…' : 'No evidence has been retrieved for this requirement yet.'}</p>
      </>
    );
  }
  if (!item.passages.length) {
    return (
      <>
        {head}
        <div className="gap-block">
          <h3>No supporting evidence retrieved in the current materials</h3>
          <p>
            This says nothing about whether you have the skill. No passage in your{' '}
            {plural(projectCount, 'project', 'projects')} matched this requirement. If you have done this, add a
            document that describes what you did.
          </p>
          <div className="gap-actions">
            <Link className="btn primary" to="/projects">
              Add supporting material
            </Link>
            <button type="button" className="btn" onClick={() => void onNotApplicable()}>
              Mark not applicable
            </button>
          </div>
        </div>
      </>
    );
  }

  const threshold = report ? report.min_score.toFixed(2) : '';
  return (
    <>
      {head}
      <p className="hint">
        Up to {report?.top_k ?? 5} passages from your own projects. A match score only finds candidates
        {threshold ? `; below ${threshold} a match is weak` : ''}. Read the passage to judge whether it supports the
        requirement.
      </p>
      {item.unmentioned.length > 0 && (
        <p className="missing">
          No retrieved passage mentions {item.unmentioned.join(', ')}. If you have used it, add a document that says so.
        </p>
      )}
      <div className="passages">
        {item.passages.map(hit => (
          <article key={hit.passage.source_id} className="passage">
            <div className="passage-head">
              <strong>{names.get(hit.passage.project_id) ?? hit.passage.project_id}</strong>
              <EvidenceChip label="self-reported" />
              {hit.weak && <Chip tone="review">Weak match</Chip>}
              <span className="score">match {hit.score.toFixed(2)}</span>
            </div>
            <Slip path={hit.passage.path} where={location(hit.passage)} text={hit.passage.text} />
          </article>
        ))}
      </div>
      {item.related_facts.length > 0 && (
        <section>
          <h3>Facts read by code</h3>
          <ul className="facts">
            {item.related_facts.map(f => (
              <li key={f.fact_id}>
                <EvidenceChip label={f.evidence_label} /> {f.text} ({names.get(f.project_id) ?? f.project_id})
              </li>
            ))}
          </ul>
          <p className="note">Declared by the project. A clue, not proof that you used it.</p>
        </section>
      )}
    </>
  );
}
