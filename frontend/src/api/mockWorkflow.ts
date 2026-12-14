/*
 * Mock mode for screens 2 to 4: the portfolio, its requirements and evidence, plan versions,
 * the review and revisions. It answers like the backend should, errors included, so the screens
 * can be built and tested before the backend exists.
 *
 * The coverage and review rules below copy backend/portfolio_ai/review.py so the demo behaves
 * like the real pipeline. In http mode the frontend never recomputes them: it shows what the
 * backend sends.
 */
import type { DemoOutcome } from './client';
import { DEMO_EVIDENCE, DEMO_PLAN, DEMO_POSTING, DEMO_REQUIREMENTS } from './demo/pipelineData';
import { ApiError } from './errors';
import type {
  CommentTarget,
  EvidenceReport,
  Highlight,
  Issue,
  Me,
  NewRequirement,
  Notice,
  PlanVersion,
  Portfolio,
  PortfolioPlan,
  PortfolioUpdate,
  Requirement,
  RequirementChange,
  RequirementCoverage,
  Review,
  ReviewComment,
  Reviewer,
  ReviewStatus,
  RevisionChange,
  RevisionProposal,
} from './types';

const isTest = import.meta.env.MODE === 'test';
const MODEL_MS = isTest ? 0 : 1200;

/** Flags that hold a highlight back until the student confirms it (domain.py REVIEW_FIRST). */
const REVIEW_FIRST = new Set([
  'CHECK_REQUIREMENT',
  'WORD_FROM_POSTING',
  'WEAK_MATCH',
  'SAYS_NOT_DONE',
  'NAMED_PERSON',
  'EDITED_BY_STUDENT',
  'REVISED_FROM_COMMENT',
]);

/** A change of wording replaces the flag of the change before (backend/portfolio_ai/editing.py). */
const CHANGE_FLAGS = new Set(['EDITED_BY_STUDENT', 'REVISED_FROM_COMMENT']);

export const DEMO_REVIEWERS: Reviewer[] = [
  { user_id: 'morgan', display_name: 'Morgan', title: 'TA (demo account)' },
  { user_id: 'sam', display_name: 'Sam', title: 'career advisor (demo account)' },
];

interface ReviewState {
  review_id: string;
  reviewer: Reviewer;
  status: ReviewStatus;
  comments: ReviewComment[];
}

interface Workflow {
  /** Null for a student who has not started a portfolio yet. */
  portfolio: Portfolio | null;
  versions: PlanVersion[];
  review: ReviewState | null;
  proposals: Map<string, RevisionProposal>;
  outcome: DemoOutcome;
  nextId: number;
}

const clone = <T>(value: T): T => structuredClone(value);
const now = () => new Date().toISOString();
const wait = (ms: number) => new Promise(resolve => setTimeout(resolve, ms));

function withNeedsReview(h: Omit<Highlight, 'needs_review'> & { needs_review?: boolean }): Highlight {
  return { ...h, needs_review: !h.confirmed_by_student && h.review_flags.some(f => REVIEW_FIRST.has(f.code)) };
}

function emptyWorkflow(): Workflow {
  return { portfolio: null, versions: [], review: null, proposals: new Map(), outcome: 'normal', nextId: 1 };
}

const DEMO_ROLE_TITLE = 'Backend Software Engineering Intern, Northwind Freight (fictional)';

function freshWorkflow(): Workflow {
  const created = '2026-11-30T16:12:00Z';
  const portfolio: Portfolio = {
    portfolio_id: 'northwind-backend',
    role_title: DEMO_ROLE_TITLE,
    posting: DEMO_POSTING,
    limits: { max_projects: DEMO_PLAN.limits.max_projects, max_highlights_per_project: DEMO_PLAN.limits.max_highlights_per_project },
    requirements: clone(DEMO_REQUIREMENTS),
    rejected_requirements: [],
    latest_plan_version: 1,
  };
  const comments: ReviewComment[] = [
    {
      comment_id: 'c1',
      target: { kind: 'highlight', highlight_id: 'H4' },
      author_name: 'Morgan',
      created_at: '2026-12-01T15:05:00Z',
      text: 'Lead with the timeout detail and drop the sentence about your partner. Keep it about your part.',
      plan_version: 1,
    },
    {
      comment_id: 'c2',
      target: { kind: 'highlight', highlight_id: 'H3' },
      author_name: 'Morgan',
      created_at: '2026-12-01T15:07:00Z',
      text: 'Good that this says it was the team’s process. Keep that wording.',
      plan_version: 1,
    },
    {
      comment_id: 'c3',
      target: { kind: 'plan' },
      author_name: 'Morgan',
      created_at: '2026-12-01T15:10:00Z',
      text: 'For a backend role I would lead with the Raft project. Your call.',
      plan_version: 1,
    },
  ];
  return {
    portfolio,
    versions: [
      {
        version: 1,
        label: 'Generated from 7 confirmed requirements',
        created_at: created,
        plan: clone(DEMO_PLAN),
        locked_highlight_ids: [],
      },
    ],
    review: { review_id: 'review-1', reviewer: DEMO_REVIEWERS[0], status: 'changes', comments },
    proposals: new Map(),
    outcome: 'normal',
    nextId: 1,
  };
}

let wf: Workflow = freshWorkflow();

/** Back to the demo data, or, with `noPortfolio`, to a student who has not started yet. */
export function resetWorkflow(noPortfolio = false) {
  wf = noPortfolio ? emptyWorkflow() : freshWorkflow();
}

export const getOutcome = () => wf.outcome;
export const setOutcome = (outcome: DemoOutcome) => {
  wf.outcome = outcome;
};

// ------------------------------------------------------------------ rules copied from review.py

type Support = Pick<RequirementCoverage, 'status' | 'message' | 'highlight_ids'>;

/** review.py support(): how the highlights that name a requirement cover it, or null if none does. */
function support(requirementId: string, highlights: Highlight[]): Support | null {
  const linked = highlights.filter(h => h.requirement_ids.includes(requirementId));
  if (!linked.length) return null;
  const ids = linked.map(h => h.highlight_id);
  const settled = linked.filter(h => !h.needs_review).map(h => h.highlight_id);
  const open = linked.filter(h => h.needs_review).map(h => h.highlight_id);
  if (!settled.length) {
    return {
      status: 'needs_review',
      message: `${open.join(', ')} may show this. Read the source and confirm it before it counts.`,
      highlight_ids: ids,
    };
  }
  let message = `Supported by ${settled.join(', ')}.`;
  if (open.length) message += ` Not counted until you confirm: ${open.join(', ')}.`;
  return { status: 'covered', message, highlight_ids: ids };
}

/** review.py _row(): confirming or editing a highlight can move a row between covered and needs_review. */
function coverageRow(row: RequirementCoverage, highlights: Highlight[]): RequirementCoverage {
  if (row.status !== 'covered' && row.status !== 'needs_review') return row;
  const found = support(row.requirement_id, highlights);
  return found ? { ...row, ...found } : row;
}

const GAP_MESSAGE =
  'No supporting evidence retrieved in the current materials. This describes the uploaded materials, not your skills. ' +
  'If you have done this, add a document that describes it, or mark the requirement as not applicable.';

/**
 * planning.py _coverage(), for a plan that was just generated. Unlike a confirmation, generation
 * can leave highlights out (limits, unconfirmed requirements), so every row is worked out again
 * from the highlights the plan really has.
 */
function planCoverage(requirements: Requirement[], highlights: Highlight[], retrieved: (r: Requirement) => RequirementCoverage | undefined): RequirementCoverage[] {
  return requirements
    .filter(r => r.status !== 'unconfirmed')
    .map(r => {
      const base = { requirement_id: r.requirement_id, text: r.text, priority: r.priority, highlight_ids: [] as string[], candidate_source_ids: [] as string[] };
      if (r.status === 'not_applicable') return { ...base, status: 'not_applicable', message: 'Not applicable to this portfolio.' };
      const row = retrieved(r);
      const candidates = row?.candidate_source_ids ?? [];
      const found = support(r.requirement_id, highlights);
      if (found) return { ...base, candidate_source_ids: candidates, ...found };
      if (!row || !candidates.length) return { ...base, status: 'gap', message: GAP_MESSAGE };
      if (row.status === 'covered' || row.status === 'needs_review') {
        return { ...base, candidate_source_ids: candidates, status: 'evidence_not_used', message: 'Passages were retrieved, but no accepted highlight uses them.' };
      }
      return { ...row, text: r.text, highlight_ids: [] };
    });
}

function teamNotice(highlights: Highlight[]): Notice | null {
  const team = highlights.filter(h => h.attribution === 'team').length;
  return team ? { code: 'TEAM_HIGHLIGHTS', message: `${team} highlight(s) describe shared team work.` } : null;
}

function reviewNotice(highlights: Highlight[]): Notice | null {
  const waiting = highlights.filter(h => h.needs_review).length;
  if (!waiting) return null;
  return {
    code: 'NEEDS_REVIEW',
    message: `${waiting} highlight(s) do not count as support until you have read the source and confirmed them.`,
  };
}

/** Recompute everything that follows from the highlights, as confirm_highlights does. */
function settle(plan: PortfolioPlan): PortfolioPlan {
  const projects = plan.projects.map(p => ({ ...p, highlights: p.highlights.map(withNeedsReview) }));
  const highlights = projects.flatMap(p => p.highlights);
  const derived = [teamNotice(highlights), reviewNotice(highlights)].filter((n): n is Notice => n !== null);
  return {
    ...plan,
    projects,
    coverage: plan.coverage.map(row => coverageRow(row, highlights)),
    notices: [...plan.notices.filter(n => n.code !== 'NEEDS_REVIEW' && n.code !== 'TEAM_HIGHLIGHTS'), ...derived],
  };
}

// ------------------------------------------------------------------ helpers

function requireRole(me: Me, role: Me['role'], what: string) {
  if (me.role !== role) throw new ApiError(403, what);
}

function findPortfolio(portfolioId: string): Portfolio {
  if (!wf.portfolio || wf.portfolio.portfolio_id !== portfolioId) throw new ApiError(404, 'This portfolio does not exist or is not yours.');
  return wf.portfolio;
}

function latest(): PlanVersion {
  const version = wf.versions[wf.versions.length - 1];
  if (!version) throw new ApiError(404, 'There is no plan yet. Generate one first.');
  return version;
}

function saveVersion(plan: PortfolioPlan, label: string, locked: string[]): PlanVersion {
  const version: PlanVersion = {
    version: latest().version + 1,
    label,
    created_at: now(),
    plan: settle(plan),
    locked_highlight_ids: locked,
  };
  wf.versions.push(version);
  if (wf.portfolio) wf.portfolio.latest_plan_version = version.version;
  return clone(version);
}

function updateHighlight(plan: PortfolioPlan, highlightId: string, change: (h: Highlight) => Highlight): PortfolioPlan {
  let found = false;
  const projects = plan.projects.map(p => ({
    ...p,
    highlights: p.highlights.map(h => {
      if (h.highlight_id !== highlightId) return h;
      found = true;
      return change(h);
    }),
  }));
  if (!found) throw new ApiError(404, `This plan has no highlight ${highlightId}.`);
  return { ...plan, projects };
}

function findHighlight(plan: PortfolioPlan, highlightId: string): Highlight {
  const h = plan.projects.flatMap(p => p.highlights).find(x => x.highlight_id === highlightId);
  if (!h) throw new ApiError(404, `This plan has no highlight ${highlightId}.`);
  return h;
}

const NUMBER = /\d+(?:[.,]\d+)?%?/g;

/**
 * The checks on a student's own edit. Proposed for the backend: the pipeline does not check
 * edits yet. Code can check numbers and team wording; it cannot confirm meaning, so a passing
 * edit is flagged for the student's review, never treated as verified.
 */
function checkEdit(text: string, h: Highlight): Issue | null {
  const quotes = h.citations.map(c => c.quote.replace(/\s+/g, ' ')).join(' ');
  const missing = (text.match(NUMBER) ?? []).filter(n => !quotes.includes(n));
  if (missing.length) {
    return {
      code: 'NUMBER_NOT_IN_QUOTE',
      message: `Not in the cited passage: ${missing.join(', ')}. Fix the number or cite a source that has it.`,
    };
  }
  const personal = /\b(I|my|led|single-handedly|alone)\b/i.test(text);
  const team = /\b(team|we|our|together|with)\b/i.test(text);
  if (h.attribution === 'team' && personal && !team) {
    return {
      code: 'PERSONAL_FROM_TEAM_SOURCE',
      message: 'The cited passage describes team work. Keep team wording, or cite a passage about your part.',
    };
  }
  return null;
}

const isDemoPosting = (posting: string) => posting.trim() === DEMO_POSTING.trim();

/** A demo stand-in for the role title the model reads from a posting: its first line. */
function roleTitle(posting: string): string {
  if (isDemoPosting(posting)) return DEMO_ROLE_TITLE;
  const first = posting.split('\n').map(l => l.trim()).find(Boolean) ?? '';
  return first.replace(/^[-*•]\s*/, '').slice(0, 120) || 'Untitled role';
}

function checkDraft(input: PortfolioUpdate) {
  const { max_projects, max_highlights_per_project } = input.limits;
  for (const n of [max_projects, max_highlights_per_project]) {
    if (!Number.isInteger(n) || n < 1 || n > 8) throw new ApiError(422, 'Limits must be whole numbers from 1 to 8.');
  }
  if (input.posting.length > 20000) throw new ApiError(422, 'Keep the posting under 20,000 characters.');
}

/** A demo stand-in for extraction on a posting other than the sample one. */
function extractLines(posting: string): { requirements: Requirement[]; rejected: Portfolio['rejected_requirements'] } {
  const requirements: Requirement[] = [];
  const rejected: Portfolio['rejected_requirements'] = [];
  let priority: Requirement['priority'] = 'required';
  for (const raw of posting.split('\n')) {
    const line = raw.trim();
    if (/nice to have|preferred|bonus/i.test(line) && !/^[-*•]/.test(line)) priority = 'preferred';
    const item = line.match(/^[-*•]\s*(.+)$/)?.[1]?.trim();
    if (!item) continue;
    if (item.length > 200) {
      rejected.push({ text: item.slice(0, 80), posting_quote: item, issues: [{ code: 'TEXT_TOO_LONG', message: 'The line is too long to be one requirement.' }] });
      continue;
    }
    requirements.push({
      requirement_id: `R${requirements.length + 1}`,
      text: item.replace(/\.$/, ''),
      priority,
      category: 'other',
      shown_by_projects: true,
      posting_quote: item,
      status: 'unconfirmed',
      edited: false,
      looks_like_instruction: /\b(ignore|assistant|AI|language model|system prompt|instructions?)\b/i.test(item),
    });
  }
  return { requirements, rejected };
}

// ------------------------------------------------------------------ the API

export function workflowApi(getMe: () => Me) {
  const student = () => requireRole(getMe(), 'student', 'Only the student can open their portfolio.');
  const reviewer = () => requireRole(getMe(), 'reviewer', 'Only the assigned reviewer can do this.');

  async function modelCall<T>(make: () => T): Promise<T> {
    await wait(MODEL_MS);
    const version = wf.versions.length ? latest().version : null;
    const unchanged = version ? ` Nothing changed: version ${version} is still your plan.` : '';
    if (wf.outcome === 'timeout') {
      throw new ApiError(504, `The model did not answer within 30 seconds.${unchanged} Try again, or keep editing by hand.`);
    }
    if (wf.outcome === 'invalid') {
      throw new ApiError(502, `The model’s answer did not match the expected format, even after one retry.${unchanged}`);
    }
    return make();
  }

  return {
    async listPortfolios() {
      await wait(0);
      student();
      return wf.portfolio ? [clone(wf.portfolio)] : [];
    },

    async createPortfolio(input: PortfolioUpdate) {
      await wait(0);
      student();
      if (wf.portfolio) throw new ApiError(409, 'You already have a portfolio. Edit its posting instead.');
      checkDraft(input);
      wf.portfolio = {
        portfolio_id: `portfolio-${++wf.nextId}`,
        role_title: roleTitle(input.posting),
        posting: input.posting,
        limits: { ...input.limits },
        requirements: [],
        rejected_requirements: [],
        latest_plan_version: null,
      };
      return clone(wf.portfolio);
    },

    async updatePortfolio(portfolioId: string, input: PortfolioUpdate) {
      await wait(0);
      student();
      const p = findPortfolio(portfolioId);
      checkDraft(input);
      p.posting = input.posting;
      p.limits = { max_projects: input.limits.max_projects, max_highlights_per_project: input.limits.max_highlights_per_project };
      return clone(p);
    },

    async extractRequirements(portfolioId: string) {
      student();
      const p = findPortfolio(portfolioId);
      if (!p.posting.trim()) throw new ApiError(422, 'Paste a job posting first.');
      return modelCall(() => {
        p.role_title = roleTitle(p.posting);
        if (isDemoPosting(p.posting)) {
          p.requirements = DEMO_REQUIREMENTS.map(r => ({ ...r, status: 'unconfirmed', edited: false }));
          p.rejected_requirements = [];
        } else {
          const { requirements, rejected } = extractLines(p.posting);
          if (!requirements.length) {
            throw new ApiError(422, 'No requirements were found. List them as lines that start with "-".');
          }
          p.requirements = requirements;
          p.rejected_requirements = rejected;
        }
        return clone(p);
      });
    },

    async addRequirement(portfolioId: string, input: NewRequirement) {
      await wait(0);
      student();
      const p = findPortfolio(portfolioId);
      const text = input.text.trim();
      if (!text || text.length > 200 || /[\r\n]/.test(text)) {
        throw new ApiError(422, 'A requirement is one line of up to 200 characters.');
      }
      const n = Math.max(0, ...p.requirements.map(r => Number(r.requirement_id.slice(1)) || 0)) + 1;
      const requirement: Requirement = {
        requirement_id: `R${n}`,
        text,
        priority: input.priority,
        category: 'other',
        shown_by_projects: true,
        posting_quote: '',
        status: 'confirmed',
        edited: true,
        looks_like_instruction: false,
      };
      p.requirements.push(requirement);
      return clone(requirement);
    },

    async changeRequirement(portfolioId: string, requirementId: string, change: RequirementChange) {
      await wait(0);
      student();
      const p = findPortfolio(portfolioId);
      const r = p.requirements.find(x => x.requirement_id === requirementId);
      if (!r) throw new ApiError(404, `There is no requirement ${requirementId}.`);
      if (change.text !== undefined) {
        const text = change.text.trim();
        if (!text || text.length > 200 || /[\r\n]/.test(text)) {
          throw new ApiError(422, 'A requirement is one line of up to 200 characters.');
        }
        if (text !== r.text) {
          r.text = text;
          r.edited = true;
        }
        r.status = 'confirmed';
      }
      if (change.status) r.status = change.status;
      return clone(r);
    },

    async getEvidence(portfolioId: string): Promise<EvidenceReport> {
      await wait(0);
      student();
      const p = findPortfolio(portfolioId);
      const demoPosting = isDemoPosting(p.posting);
      const items = p.requirements
        .filter(r => r.status !== 'not_applicable')
        .map(r => {
          const demo = demoPosting && r.posting_quote ? DEMO_EVIDENCE.items.find(i => i.requirement.requirement_id === r.requirement_id) : undefined;
          return {
            requirement: clone(r),
            passages: demo ? clone(demo.passages) : [],
            related_facts: demo ? clone(demo.related_facts) : [],
            unmentioned: demo ? [...demo.unmentioned] : [],
          };
        });
      return { ...clone(DEMO_EVIDENCE), items };
    },

    async getPlan(portfolioId: string) {
      await wait(0);
      student();
      findPortfolio(portfolioId);
      return wf.versions.length ? clone(latest()) : null;
    },

    async listPlanVersions(portfolioId: string) {
      await wait(0);
      findPortfolio(portfolioId);
      return wf.versions.map(({ version, label, created_at }) => ({ version, label, created_at })).reverse();
    },

    async generatePlan(portfolioId: string) {
      student();
      const p = findPortfolio(portfolioId);
      const open = p.requirements.filter(r => r.status === 'unconfirmed');
      if (open.length) {
        throw new ApiError(409, `Confirm or dismiss every requirement before planning (${open.length} left).`);
      }
      const confirmed = p.requirements.filter(r => r.status === 'confirmed');
      if (!confirmed.length) throw new ApiError(409, 'Confirm at least one requirement first.');

      // Locked highlights stay exactly as they are, in the project they are in. If they no longer
      // fit the limits, say so instead of dropping one.
      const previous = wf.versions.length ? latest() : null;
      const lockedIds = new Set(previous?.locked_highlight_ids ?? []);
      const lockedByProject = new Map<string, Highlight[]>();
      for (const project of previous?.plan.projects ?? []) {
        const kept = project.highlights.filter(h => lockedIds.has(h.highlight_id));
        if (kept.length) lockedByProject.set(project.project_id, kept);
      }
      if (lockedByProject.size > p.limits.max_projects) {
        throw new ApiError(
          422,
          `You locked highlights in ${lockedByProject.size} projects, but the limit is ${p.limits.max_projects}. ` +
            'Unlock highlights in the projects you want to leave out, or raise the limit.',
        );
      }
      for (const [projectId, kept] of lockedByProject) {
        if (kept.length > p.limits.max_highlights_per_project) {
          const name = previous!.plan.projects.find(x => x.project_id === projectId)!.name;
          throw new ApiError(
            422,
            `You locked ${kept.length} highlights in ${name}, but the limit is ${p.limits.max_highlights_per_project} per project. ` +
              'Unlock some of them, or raise the limit.',
          );
        }
      }

      return modelCall(() => {
        const fresh = clone(DEMO_PLAN);
        const limits = { ...fresh.limits, ...p.limits };
        // The demo can only retrieve for the sample posting's own requirements (see getEvidence).
        const backed = (r: Requirement) => isDemoPosting(p.posting) && r.posting_quote !== '';
        const usable = new Set(confirmed.filter(backed).map(r => r.requirement_id));
        const rejected: PortfolioPlan['rejected_highlights'] = usable.size ? fresh.rejected_highlights : [];

        // What the model proposes for each project, with locked highlights in their place.
        const candidates = fresh.projects.map(project => {
          const locked = lockedByProject.get(project.project_id) ?? [];
          const room = limits.max_highlights_per_project - locked.length;
          const proposed = project.highlights.filter(h => !lockedIds.has(h.highlight_id) && h.requirement_ids.some(id => usable.has(id)));
          for (const h of proposed.slice(room)) {
            rejected.push({
              project_id: project.project_id,
              text: h.text,
              issues: [{ code: 'HIGHLIGHT_LIMIT', message: `Only ${limits.max_highlights_per_project} per project are kept.` }],
              evidence_label: h.evidence_label,
            });
          }
          const chosen = new Set([...locked, ...proposed.slice(0, room)].map(h => h.highlight_id));
          const byId = new Map([...project.highlights, ...locked].map(h => [h.highlight_id, h]));
          const order = [...new Set([...project.highlights.map(h => h.highlight_id), ...locked.map(h => h.highlight_id)])];
          return { ...project, highlights: order.filter(id => chosen.has(id)).map(id => byId.get(id)!) };
        });

        // Projects with a locked highlight are always in; the rest fill the remaining places by rank.
        const withHighlights = candidates.filter(x => x.highlights.length);
        const room = limits.max_projects - lockedByProject.size;
        const others = withHighlights.filter(x => !lockedByProject.has(x.project_id));
        const inPlan = new Set([...lockedByProject.keys(), ...others.slice(0, room).map(x => x.project_id)]);
        const cut = others.slice(room);
        for (const project of cut) {
          for (const h of project.highlights) {
            rejected.push({
              project_id: project.project_id,
              text: h.text,
              issues: [{ code: 'PROJECT_LIMIT', message: `Only ${limits.max_projects} projects are kept.` }],
              evidence_label: h.evidence_label,
            });
          }
        }
        const projects = withHighlights
          .filter(x => inPlan.has(x.project_id))
          .map((x, i) => ({ ...x, position: i + 1 }));
        const planned = projects.flatMap(x => x.highlights).map(withNeedsReview);
        const related = (ids: string[]) => [...new Set(ids)].filter(id => usable.has(id)).sort().join(', ');

        const excluded: PortfolioPlan['excluded_projects'] = [
          ...fresh.excluded_projects,
          ...cut.map(x => ({
            project_id: x.project_id,
            name: x.name,
            code: 'PROJECT_LIMIT',
            reason: `Its passages relate to ${related(x.highlights.flatMap(h => h.requirement_ids))}, but the plan already has your limit of ${limits.max_projects} projects.`,
          })),
          ...candidates
            .filter(x => !x.highlights.length)
            .map(x => ({ project_id: x.project_id, name: x.name, code: 'NO_EVIDENCE', reason: 'No passage from this project was retrieved for the confirmed requirements.' })),
        ];

        // Without a single retrieved passage there is nothing to ask the model about.
        const proposedCount = planned.filter(h => !lockedIds.has(h.highlight_id)).length;
        const attempts = usable.size
          ? [{ ...fresh.run.attempts[0], proposed: proposedCount + rejected.length, accepted: proposedCount, dropped: rejected.map(r => `${r.text} [${r.issues[0].code}]`) }]
          : [];
        const notices: Notice[] = rejected.length
          ? [{ code: 'HIGHLIGHTS_DROPPED', message: `The model proposed ${proposedCount + rejected.length} highlights. ${proposedCount} passed the checks and ${rejected.length} were dropped.` }]
          : [];

        const plan: PortfolioPlan = {
          ...fresh,
          limits,
          projects,
          excluded_projects: excluded,
          coverage: planCoverage(p.requirements, planned, r => (backed(r) ? fresh.coverage.find(c => c.requirement_id === r.requirement_id) : undefined)),
          rejected_highlights: rejected,
          notices,
          run: usable.size ? { ...fresh.run, attempts } : { ...fresh.run, input_tokens: 0, output_tokens: 0, duration_ms: 0, attempts },
        };
        const label = lockedIds.size ? 'Regenerated, locked highlights kept' : `Generated from ${confirmed.length} confirmed requirements`;
        if (!previous) {
          wf.versions.push({ version: 1, label, created_at: now(), plan: settle(plan), locked_highlight_ids: [] });
          p.latest_plan_version = 1;
          return clone(latest());
        }
        return saveVersion(plan, label, [...lockedIds]);
      });
    },

    async confirmHighlight(portfolioId: string, highlightId: string) {
      await wait(0);
      student();
      findPortfolio(portfolioId);
      const current = latest();
      const h = findHighlight(current.plan, highlightId);
      if (!h.needs_review) throw new ApiError(409, `${highlightId} does not need your review.`);
      const plan = updateHighlight(current.plan, highlightId, x => ({ ...x, confirmed_by_student: true }));
      return saveVersion(plan, `You confirmed ${highlightId}`, current.locked_highlight_ids);
    },

    async editHighlight(portfolioId: string, highlightId: string, text: string) {
      await wait(0);
      student();
      findPortfolio(portfolioId);
      const current = latest();
      if (current.locked_highlight_ids.includes(highlightId)) throw new ApiError(409, 'Unlock this highlight before you edit it.');
      const h = findHighlight(current.plan, highlightId);
      const clean = text.trim().replace(/\s+/g, ' ');
      if (!clean) throw new ApiError(422, 'A highlight needs some text.');
      if (clean.length > current.plan.limits.max_highlight_chars) {
        throw new ApiError(422, `Keep a highlight under ${current.plan.limits.max_highlight_chars} characters.`);
      }
      if (clean === h.text) return clone(current);
      const problem = checkEdit(clean, h);
      if (problem) throw new ApiError(422, problem.message);
      const flag: Issue = { code: 'EDITED_BY_STUDENT', message: 'You edited this highlight. Check that its source still supports the new wording.' };
      const plan = updateHighlight(current.plan, highlightId, x => ({
        ...x,
        text: clean,
        confirmed_by_student: false,
        review_flags: [...x.review_flags.filter(f => !CHANGE_FLAGS.has(f.code)), flag],
      }));
      return saveVersion(plan, `You edited ${highlightId}`, current.locked_highlight_ids);
    },

    async lockHighlight(portfolioId: string, highlightId: string, locked: boolean) {
      await wait(0);
      student();
      findPortfolio(portfolioId);
      const current = latest();
      findHighlight(current.plan, highlightId);
      const ids = new Set(current.locked_highlight_ids);
      if (locked === ids.has(highlightId)) return clone(current);
      if (locked) ids.add(highlightId);
      else ids.delete(highlightId);
      return saveVersion(current.plan, `You ${locked ? 'locked' : 'unlocked'} ${highlightId}`, [...ids]);
    },

    async listReviewers() {
      await wait(0);
      student();
      return clone(DEMO_REVIEWERS);
    },

    async requestReview(portfolioId: string, reviewerId: string) {
      await wait(0);
      student();
      findPortfolio(portfolioId);
      latest();
      const chosen = DEMO_REVIEWERS.find(r => r.user_id === reviewerId);
      if (!chosen) throw new ApiError(422, 'Choose a reviewer from the list.');
      if (!wf.review || wf.review.reviewer.user_id !== reviewerId) {
        wf.review = { review_id: `review-${++wf.nextId}`, reviewer: chosen, status: 'pending', comments: [] };
      } else {
        wf.review.status = 'pending';
      }
      return reviewView(wf.review);
    },

    async getReview(portfolioId: string) {
      await wait(0);
      student();
      findPortfolio(portfolioId);
      return wf.review && wf.versions.length ? reviewView(wf.review) : null;
    },

    async listAssignedReviews() {
      await wait(0);
      reviewer();
      const me = getMe();
      return wf.review && wf.review.reviewer.user_id === me.user_id && wf.versions.length ? [reviewView(wf.review)] : [];
    },

    async addComment(reviewId: string, target: CommentTarget, text: string) {
      await wait(0);
      reviewer();
      const review = assignedReview(reviewId, getMe());
      const clean = text.trim();
      if (!clean || clean.length > 400) throw new ApiError(422, 'A comment is 1 to 400 characters.');
      if (target.kind === 'highlight') findHighlight(latest().plan, target.highlight_id);
      const comment: ReviewComment = {
        comment_id: `c${++wf.nextId}`,
        target,
        author_name: getMe().display_name,
        created_at: now(),
        text: clean,
        plan_version: latest().version,
      };
      review.comments.push(comment);
      return clone(comment);
    },

    async setReviewStatus(reviewId: string, status: Exclude<ReviewStatus, 'pending'>) {
      await wait(0);
      reviewer();
      assignedReview(reviewId, getMe()).status = status;
    },

    async proposeRevision(portfolioId: string, commentIds: string[]) {
      student();
      findPortfolio(portfolioId);
      const review = wf.review;
      if (!review) throw new ApiError(409, 'Ask for a review first.');
      if (!commentIds.length) throw new ApiError(422, 'Pick at least one comment.');
      const picked = commentIds.map(id => {
        const c = review.comments.find(x => x.comment_id === id);
        if (!c) throw new ApiError(404, 'One of these comments no longer exists.');
        return c;
      });
      return modelCall(() => {
        const base = latest();
        let plan = clone(base.plan);
        const changes: RevisionChange[] = [];
        for (const c of picked) changes.push(...revise(c, base, plan, next => (plan = next)));
        const proposal: RevisionProposal = {
          proposal_id: `proposal-${++wf.nextId}`,
          base_version: base.version,
          comment_ids: commentIds,
          changes,
          checks: [
            'Every rewritten highlight keeps its citation, and every number in it appears in the cited passage.',
            `Locked highlights are unchanged (${base.locked_highlight_ids.length ? base.locked_highlight_ids.join(', ') : 'none locked'}).`,
            'Highlights the comments do not mention are unchanged.',
          ],
          plan: settle(plan),
        };
        wf.proposals.set(proposal.proposal_id, proposal);
        return clone(proposal);
      });
    },

    async acceptRevision(portfolioId: string, proposalId: string) {
      await wait(0);
      student();
      findPortfolio(portfolioId);
      const proposal = wf.proposals.get(proposalId);
      if (!proposal) throw new ApiError(404, 'This proposal was already accepted or rejected.');
      if (proposal.base_version !== latest().version) {
        throw new ApiError(409, `The plan changed since this proposal was made (now version ${latest().version}). Propose the revision again.`);
      }
      if (!proposal.changes.some(c => c.kind !== 'unchanged')) throw new ApiError(409, 'This proposal changes nothing.');
      wf.proposals.delete(proposalId);
      return saveVersion(proposal.plan, 'Revision from reviewer comments', latest().locked_highlight_ids);
    },

    async rejectRevision(portfolioId: string, proposalId: string) {
      await wait(0);
      student();
      findPortfolio(portfolioId);
      wf.proposals.delete(proposalId);
    },
  };
}

function reviewView(state: ReviewState): Review {
  // A review only exists once the student has a portfolio and a plan.
  const portfolio = wf.portfolio!;
  return clone({
    review_id: state.review_id,
    portfolio_id: portfolio.portfolio_id,
    student_name: 'Riley',
    role_title: portfolio.role_title,
    reviewer: state.reviewer,
    status: state.status,
    plan: latest(),
    comments: state.comments,
  });
}

function assignedReview(reviewId: string, me: Me): ReviewState {
  const review = wf.review;
  // Unknown and not-yours give the same answer, so a reviewer cannot probe other reviews.
  if (!review || review.review_id !== reviewId || review.reviewer.user_id !== me.user_id) {
    throw new ApiError(404, 'This review does not exist or is not assigned to you.');
  }
  return review;
}

/** Prepared answers for the demo comments. The real backend asks the model for each comment. */
const REWRITES: Record<string, { highlight_id: string; after: string }> = {
  c1: {
    highlight_id: 'H4',
    after:
      'Implemented leader election and log replication; leader election uses randomized timeouts between 150 and 300 milliseconds, so two servers rarely start an election at the same time.',
  },
};

function revise(c: ReviewComment, base: PlanVersion, plan: PortfolioPlan, set: (p: PortfolioPlan) => void): RevisionChange[] {
  const target = c.target;
  if (target.kind === 'highlight' && base.locked_highlight_ids.includes(target.highlight_id)) {
    return [{ kind: 'unchanged', comment_id: c.comment_id, reason: `You locked ${target.highlight_id}, so it is not changed.` }];
  }
  const rewrite = REWRITES[c.comment_id];
  if (rewrite) {
    const h = plan.projects.flatMap(p => p.highlights).find(x => x.highlight_id === rewrite.highlight_id);
    if (!h) return [{ kind: 'unchanged', comment_id: c.comment_id, reason: 'The highlight is no longer in the plan.' }];
    if (h.text === rewrite.after) return [{ kind: 'unchanged', comment_id: c.comment_id, reason: 'The highlight already says this.' }];
    const cite = h.citations[0];
    // As in the backend: new wording needs the student's review again before it counts.
    const flag: Issue = {
      code: 'REVISED_FROM_COMMENT',
      message: 'Rewritten from a reviewer comment. Check that its source still supports the new wording.',
    };
    set(
      updateHighlight(plan, h.highlight_id, x => ({
        ...x,
        text: rewrite.after,
        confirmed_by_student: false,
        review_flags: [...x.review_flags.filter(f => !CHANGE_FLAGS.has(f.code)), flag],
      })),
    );
    return [
      {
        kind: 'rewrite',
        comment_id: c.comment_id,
        highlight_id: h.highlight_id,
        before: h.text,
        after: rewrite.after,
        citation: `${cite.path}, ${cite.section}, lines ${cite.start_line}-${cite.end_line}`,
      },
    ];
  }
  if (c.comment_id === 'c3') {
    const order = plan.projects.map(p => p.project_id);
    if (order[0] === 'raft-kv' || !order.includes('raft-kv')) {
      return [{ kind: 'unchanged', comment_id: c.comment_id, reason: 'Raft Key-Value Store is already first, or not in the plan.' }];
    }
    const after = ['raft-kv', ...order.filter(id => id !== 'raft-kv')];
    const byId = new Map(plan.projects.map(p => [p.project_id, p]));
    set({ ...plan, projects: after.map((id, i) => ({ ...byId.get(id)!, position: i + 1 })) });
    const names = (ids: string[]) => ids.map(id => byId.get(id)!.name);
    return [{ kind: 'reorder', comment_id: c.comment_id, before: names(order), after: names(after) }];
  }
  if (c.comment_id === 'c2') {
    return [{ kind: 'unchanged', comment_id: c.comment_id, reason: 'The comment asks to keep the wording, so nothing changes.' }];
  }
  return [
    {
      kind: 'unchanged',
      comment_id: c.comment_id,
      reason: 'In the demo only the sample comments have prepared revisions. The app asks the model for this one.',
    },
  ];
}
