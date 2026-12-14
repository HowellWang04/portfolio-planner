/*
 * Screen 1: the project library. The student adds projects once and reuses them for every
 * role: upload material, check what was read, mark their part of team work, or write a
 * statement for a project with no README. Mock-up: docs/mockups/html/index.html#projects.
 */
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { api } from '../api/client';
import type {
  Contribution,
  ContributionMark,
  DocumentInfo,
  ProjectContext,
  ProjectDetail,
  ProjectStatement,
  ProjectSummary,
  ReadmeChecklist,
} from '../api/types';
import { EvidenceChip } from '../components/Chip';
import { useToast } from '../components/toastContext';
import { plural, projectKind, projectOrigin } from '../format';
import { classifyUpload, UPLOAD_ACCEPT } from '../upload';
import { usePageTitle } from '../usePageTitle';
import { useResource } from '../useResource';

const INDEXING_POLL_MS = 1000;

export function ProjectLibrary() {
  usePageTitle('Project library');
  const [params, setParams] = useSearchParams();
  const list = useResource('projects', () => api.listProjects());
  const projects = list.data ?? [];
  const selectedId = params.get('project') ?? projects[0]?.project_id ?? null;
  const detail = useResource(selectedId, () => api.getProject(selectedId!));

  const select = (projectId: string) => setParams({ project: projectId }, { replace: true });

  // Both the list row and the detail show derived status, so refresh them together.
  const refresh = async () => {
    await Promise.all([list.reload(), detail.reload()]);
  };

  // While a file is indexing, ask again until the backend reports it is done.
  const indexing = detail.data?.documents.some(d => d.status === 'indexing') ?? false;
  const reloadDetail = detail.reload;
  useEffect(() => {
    if (!indexing) return;
    const timer = setInterval(() => void reloadDetail(), INDEXING_POLL_MS);
    return () => clearInterval(timer);
  }, [indexing, reloadDetail]);

  return (
    <>
      <header className="page-head">
        <div>
          <h1>Project library</h1>
          <p className="lede">
            Add projects once and reuse them for every role. One project is enough to start a portfolio; you can
            add the rest later.
          </p>
        </div>
      </header>

      {list.error && <ErrorBanner message={list.error} onRetry={list.reload} />}

      {detail.data && <UploadBar project={detail.data} onUploaded={refresh} />}

      <div className="library">
        <nav className="project-list" aria-label="Your projects">
          {list.loading && !list.data && <p className="hint">Loading your projects…</p>}
          {projects.map(p => (
            <ProjectRow key={p.project_id} project={p} current={p.project_id === selectedId} onSelect={select} />
          ))}
          <NewProject
            onCreated={async created => {
              await list.reload();
              select(created.project_id);
            }}
          />
        </nav>
        <article className="sheet" aria-busy={detail.loading}>
          {detail.error && <ErrorBanner message={detail.error} onRetry={detail.reload} />}
          {!detail.data && !detail.error && selectedId && <p className="hint">Loading the project…</p>}
          {!selectedId && list.data && (
            <p className="hint">Your library is empty. Add your first project with “New project”.</p>
          )}
          {detail.data && (
            // Keyed by project so a half-written statement never carries over to another project.
            <ProjectSheet key={detail.data.project_id} project={detail.data} onChanged={refresh} />
          )}
        </article>
      </div>

      <div className="next-bar">
        <p>{list.data ? `${plural(projects.length, 'project', 'projects')} in your library.` : ''}</p>
        <Link className="btn primary" to="/evidence">
          Start a portfolio for a role
        </Link>
      </div>
    </>
  );
}

// ------------------------------------------------------------------ list

function ProjectRow({
  project,
  current,
  onSelect,
}: {
  project: ProjectSummary;
  current: boolean;
  onSelect: (id: string) => void;
}) {
  return (
    <button
      type="button"
      className="project-row"
      aria-current={current}
      onClick={() => onSelect(project.project_id)}
    >
      <strong>{project.name}</strong>
      <span>{projectKind(project)}</span>
      <span>
        {project.readme_sections_found === null
          ? 'No README: project statement'
          : `README: ${project.readme_sections_found} of 5 sections`}
      </span>
      {project.is_team &&
        (project.unmarked_contributions > 0 ? (
          <span className="warn">Your part is not marked yet</span>
        ) : (
          <span>Your part is marked</span>
        ))}
    </button>
  );
}

function NewProject({ onCreated }: { onCreated: (p: ProjectSummary) => Promise<void> }) {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [name, setName] = useState('');
  const [context, setContext] = useState<ProjectContext>('course');
  const [isTeam, setIsTeam] = useState(false);
  const [teamSize, setTeamSize] = useState(3);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  if (!open) {
    return (
      <button type="button" className="btn ghost" onClick={() => setOpen(true)}>
        New project
      </button>
    );
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      const created = await api.createProject({
        name: name.trim(),
        context,
        is_team: isTeam,
        team_size: isTeam ? teamSize : null,
      });
      await onCreated(created);
      toast(`Added ${created.name}. Now add its README, report or notes.`);
      setOpen(false);
      setName('');
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="sheet new-project" onSubmit={submit} aria-label="New project">
      <label className="field">
        Project name
        <input value={name} onChange={e => setName(e.target.value)} maxLength={200} required autoFocus />
      </label>
      <label className="field">
        Kind
        <select value={context} onChange={e => setContext(e.target.value as ProjectContext)}>
          <option value="course">Course project</option>
          <option value="personal">Personal project</option>
        </select>
      </label>
      <label className="option">
        <input type="checkbox" checked={isTeam} onChange={e => setIsTeam(e.target.checked)} /> Team project
      </label>
      {isTeam && (
        <label className="field">
          People on the team, you included
          <input
            type="number"
            min={2}
            max={50}
            value={teamSize}
            onChange={e => setTeamSize(Math.round(Number(e.target.value)))}
          />
        </label>
      )}
      {error && (
        <p className="missing" role="alert">
          {error}
        </p>
      )}
      <div className="actions">
        <button type="submit" className="btn small primary" disabled={saving}>
          {saving ? 'Adding…' : 'Add project'}
        </button>
        <button type="button" className="btn small" onClick={() => setOpen(false)}>
          Cancel
        </button>
      </div>
    </form>
  );
}

// ------------------------------------------------------------------ upload

function UploadBar({ project, onUploaded }: { project: ProjectDetail; onUploaded: () => Promise<void> }) {
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const upload = async (files: FileList | null) => {
    if (!files?.length) return;
    setBusy(true);
    setError('');
    const problems: string[] = [];
    let added = 0;
    for (const file of Array.from(files)) {
      const check = classifyUpload(file);
      if (!check.ok) {
        problems.push(check.message);
        continue;
      }
      try {
        await api.uploadDocument(project.project_id, file);
        added += 1;
      } catch (e) {
        problems.push(`${file.name}: ${e instanceof Error ? e.message : String(e)}`);
      }
    }
    if (input.current) input.current.value = '';
    setBusy(false);
    setError(problems.join(' '));
    if (added) {
      toast(`Added ${plural(added, 'file', 'files')}. Indexing runs in the background.`);
      await onUploaded();
    }
  };

  return (
    <section className="upload" aria-labelledby="upload-title">
      <div>
        <h2 id="upload-title">Add material to {project.name}</h2>
        <p>Markdown, plain text or text-based PDF. Reports and notes count, not only READMEs.</p>
        {error && (
          <p className="missing" role="alert">
            {error}
          </p>
        )}
      </div>
      <div className="upload-actions">
        <input
          ref={input}
          type="file"
          multiple
          accept={UPLOAD_ACCEPT}
          className="visually-hidden"
          id="upload-input"
          tabIndex={-1}
          onChange={e => void upload(e.target.files)}
        />
        <button type="button" className="btn primary" disabled={busy} onClick={() => input.current?.click()}>
          {busy ? 'Uploading…' : 'Choose files'}
        </button>
        <button type="button" className="btn" disabled>
          Import from GitHub
        </button>
        <span className="tag-ext">Should-have extension</span>
      </div>
    </section>
  );
}

// ------------------------------------------------------------------ detail

function ProjectSheet({ project, onChanged }: { project: ProjectDetail; onChanged: () => Promise<void> }) {
  const showStatement = !project.readme_checklist;
  return (
    <>
      <header className="detail-head">
        <h2>{project.name}</h2>
        <p>
          {projectKind(project)}. Source: {projectOrigin(project)}.
        </p>
      </header>

      {showStatement && <StatementForm project={project} onSaved={onChanged} />}

      {(project.documents.length > 0 || !showStatement) && <Files documents={project.documents} />}

      {project.readme_checklist && <Checklist checklist={project.readme_checklist} />}

      {project.is_team ? (
        <Contributions project={project} onChanged={onChanged} />
      ) : (
        <section className="sheet-section">
          <h3>Your part</h3>
          <p className="note">Solo project: claims from its materials are treated as your own work.</p>
        </section>
      )}

      <section className="sheet-section">
        <h3>Facts read by code</h3>
        {project.facts.length ? (
          <ul className="facts">
            {project.facts.map(f => (
              <li key={f.fact_id}>
                <EvidenceChip label={f.evidence_label} /> {f.text}
              </li>
            ))}
          </ul>
        ) : (
          <p className="note">No dependency files uploaded.</p>
        )}
        <p className="note">
          A declared dependency is a clue. It does not show that you worked on that part or how well you know the
          tool.
        </p>
        <p className="note">
          {project.commit_history
            ? `${project.commit_history.count} commits on ${project.commit_history.branch}. Context only: commit counts are never turned into a share of the work.`
            : 'Commit history: not available for uploaded files. This is not the same as zero commits.'}
        </p>
      </section>
    </>
  );
}

function Files({ documents }: { documents: DocumentInfo[] }) {
  return (
    <section className="sheet-section">
      <h3>Files</h3>
      {documents.length ? (
        <ul className="files">
          {documents.map(d => (
            <li key={d.document_id}>
              <code>{d.path}</code>
              <FileStatus doc={d} />
            </li>
          ))}
        </ul>
      ) : (
        <p className="note">No files yet. Add a README, a report or your notes above.</p>
      )}
      <p className="note">
        Uploading a file again saves a new version. Existing plans keep citing the version they used.
      </p>
    </section>
  );
}

function FileStatus({ doc }: { doc: DocumentInfo }) {
  const version = doc.version > 1 ? ` (version ${doc.version})` : '';
  switch (doc.status) {
    case 'used':
      return (
        <span className="file-status used">
          Used as evidence{doc.note ? `, ${doc.note}` : ''}
          {version}
        </span>
      );
    case 'manifest':
      return <span className="file-status">Read by code for facts{version}</span>;
    case 'indexing':
      return <span className="file-status indexing">Indexing…</span>;
    case 'failed':
      return <span className="file-status failed">Could not read: {doc.reason}</span>;
    default:
      return <span className="file-status">Not used: {doc.reason}</span>;
  }
}

const CHECKLIST: [keyof ReadmeChecklist, string][] = [
  ['purpose', 'Purpose'],
  ['role', 'Your role'],
  ['tech', 'Technology choices'],
  ['results', 'Results'],
  ['run', 'How to run'],
];

function Checklist({ checklist }: { checklist: ReadmeChecklist }) {
  return (
    <section className="sheet-section">
      <h3>README checklist</h3>
      <ul className="checklist">
        {CHECKLIST.map(([key, label]) => (
          <li key={key} className={checklist[key] ? 'yes' : 'no'}>
            {label}
            {checklist[key] ? '' : ': missing'}
          </li>
        ))}
      </ul>
      <p className="note">
        This checks completeness only. It never judges whether the project is good or whether its claims are true,
        and a missing section never blocks you.
      </p>
    </section>
  );
}

const MARKS: [Exclude<ContributionMark, 'unmarked'>, string][] = [
  ['mine', 'Mine'],
  ['shared', 'Shared'],
  ['not_sure', 'Not sure'],
];

function Contributions({ project, onChanged }: { project: ProjectDetail; onChanged: () => Promise<void> }) {
  const toast = useToast();
  const [saving, setSaving] = useState<string | null>(null);

  const mark = async (c: Contribution, value: ContributionMark) => {
    setSaving(c.contribution_id);
    try {
      await api.setContributionMark(project.project_id, c.contribution_id, value);
      await onChanged();
    } catch (e) {
      toast(`Not saved: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setSaving(null);
    }
  };

  return (
    <section className="sheet-section">
      <h3>Your part in this team project</h3>
      <p className="note">
        Personal highlights only come from work you mark as yours. Shared work keeps team wording, and work marked
        “Not sure” is never used for a personal claim.
      </p>
      {project.contributions.length ? (
        <ul className="contrib">
          {project.contributions.map(c => (
            <li key={c.contribution_id}>
              <span>{c.text}</span>
              <span className="seg" role="radiogroup" aria-label={`Who did: ${c.text}`}>
                {MARKS.map(([value, label]) => (
                  <label key={value}>
                    <input
                      type="radio"
                      name={`contrib-${c.contribution_id}`}
                      value={value}
                      checked={c.mark === value}
                      disabled={saving === c.contribution_id}
                      onChange={() => void mark(c, value)}
                    />
                    {label}
                  </label>
                ))}
              </span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="note">
          No parts listed yet. Add the parts of the project, such as an endpoint, a screen or a test suite, then mark
          which ones were yours. Until one is marked Mine, this project is left out of personal highlights.
        </p>
      )}
      <AddPart project={project} onAdded={onChanged} />
    </section>
  );
}

function AddPart({ project, onAdded }: { project: ProjectDetail; onAdded: () => Promise<void> }) {
  const [text, setText] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      await api.addContribution(project.project_id, text);
      setText('');
      await onAdded();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="add-part" onSubmit={e => void submit(e)} aria-label="Add a part">
      <label className="field">
        A part of the project, in a few words
        <input value={text} onChange={e => setText(e.target.value)} maxLength={200} placeholder="For example: the search endpoint" />
      </label>
      <button type="submit" className="btn small" disabled={saving || !text.trim()}>
        {saving ? 'Adding…' : 'Add part'}
      </button>
      {error && (
        <p className="missing" role="alert">
          {error}
        </p>
      )}
    </form>
  );
}

const EMPTY_STATEMENT: ProjectStatement = { purpose: '', did: '', tech: '', results: '' };

function StatementForm({ project, onSaved }: { project: ProjectDetail; onSaved: () => Promise<void> }) {
  const toast = useToast();
  const [draft, setDraft] = useState<ProjectStatement>(project.statement ?? EMPTY_STATEMENT);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const set = (key: keyof ProjectStatement) => (e: { target: { value: string } }) =>
    setDraft(d => ({ ...d, [key]: e.target.value }));

  const save = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError('');
    try {
      await api.saveStatement(project.project_id, draft);
      await onSaved();
      toast('Statement saved. It will be labeled self-reported wherever it is cited.');
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="sheet-section">
      <h3>Project statement</h3>
      <p className="note">
        This project has no README. Answer what you can. Saved answers are labeled self-reported wherever they are
        cited, and blank fields are never filled in for you.
      </p>
      <form className="statement" onSubmit={save}>
        <label className="field">
          What the project does
          <textarea rows={2} maxLength={1000} value={draft.purpose} onChange={set('purpose')} />
        </label>
        <label className="field">
          What you did yourself
          <textarea rows={2} maxLength={1000} value={draft.did} onChange={set('did')} />
        </label>
        <label className="field">
          Technologies
          <input maxLength={1000} value={draft.tech} onChange={set('tech')} />
        </label>
        <label className="field">
          Results, if any
          <textarea
            rows={2}
            maxLength={1000}
            value={draft.results}
            onChange={set('results')}
            placeholder="Leave blank if there is nothing to report"
          />
        </label>
        {error && (
          <p className="missing" role="alert">
            {error}
          </p>
        )}
        <button type="submit" className="btn primary" disabled={saving} style={{ justifySelf: 'start' }}>
          {saving ? 'Saving…' : 'Save statement'}
        </button>
      </form>
    </section>
  );
}

function ErrorBanner({ message, onRetry }: { message: string; onRetry: () => Promise<void> }) {
  return (
    <div className="banner banner-error" role="alert">
      <strong>{message}</strong>
      <div className="actions">
        <button type="button" className="btn small" onClick={() => void onRetry()}>
          Try again
        </button>
      </div>
    </div>
  );
}
