/*
 * The JSON shapes the frontend expects from the backend.
 *
 * Field names and enum values follow backend/portfolio_ai/domain.py (snake_case, the same
 * string values), so a Pydantic `model_dump(mode="json")` can be returned as is. Shapes the
 * pipeline does not define (users, project summaries, upload status) are a proposal for the
 * FastAPI layer; see the API table in docs/spec.md.
 */

// ------------------------------------------------------------------ users

export type Role = 'student' | 'reviewer';

export interface Me {
  user_id: string;
  display_name: string;
  role: Role;
  /** Shown after the name, for example "TA" or "demo student". */
  title: string;
}

// ------------------------------------------------------------------ shared enums (domain.py)

export type EvidenceLabel = 'code-observed' | 'self-reported' | 'unsupported';

export type DocumentKind = 'readme' | 'report' | 'notes' | 'statement' | 'manifest';

export type ContributionMark = 'mine' | 'shared' | 'not_sure' | 'unmarked';

// ------------------------------------------------------------------ project library

export type ProjectContext = 'course' | 'personal';

/** Where the material came from. `github` is the should-have import extension. */
export type ProjectOrigin = 'upload' | 'github' | 'statement';

/**
 * What the backend did with one uploaded file.
 * - `indexing`: saved, being split and embedded in the background
 * - `used`: its passages can be cited as evidence
 * - `manifest`: read by code for facts only (requirements.txt, package.json, ...)
 * - `excluded`: kept out on purpose; `reason` says why
 * - `failed`: could not be read; `reason` says why
 */
export type DocumentStatus = 'indexing' | 'used' | 'manifest' | 'excluded' | 'failed';

export interface DocumentInfo {
  document_id: string;
  path: string;
  /** Null for a file that was excluded before it was classified. */
  kind: DocumentKind | null;
  version: number;
  status: DocumentStatus;
  /** Extra detail for a used file, for example "text PDF, 9 pages". */
  note?: string;
  /** Why an excluded or failed file is not used. */
  reason?: string;
}

export interface Contribution {
  contribution_id: string;
  text: string;
  mark: ContributionMark;
}

/** Which of the five README sections the backend found. It judges completeness only. */
export interface ReadmeChecklist {
  purpose: boolean;
  role: boolean;
  tech: boolean;
  results: boolean;
  run: boolean;
}

/** The student's own answers for a project with no README. Cited as self-reported. */
export interface ProjectStatement {
  purpose: string;
  did: string;
  tech: string;
  results: string;
}

/** One code-observed fact, worded by code (domain.py `ObservedFact.statement`). */
export interface FactLine {
  fact_id: string;
  text: string;
  evidence_label: EvidenceLabel;
}

export interface CommitHistory {
  count: number;
  branch: string;
}

/** One row of `GET /api/projects`. */
export interface ProjectSummary {
  project_id: string;
  name: string;
  context: ProjectContext;
  is_team: boolean;
  /** 2 or more for a team project, null for a solo one. */
  team_size: number | null;
  origin: ProjectOrigin;
  /** How many of the 5 README sections were found; null when there is no README. */
  readme_sections_found: number | null;
  /** Team contributions still `unmarked`. Always 0 for a solo project. */
  unmarked_contributions: number;
}

/** `GET /api/projects/{project_id}`. */
export interface ProjectDetail extends ProjectSummary {
  documents: DocumentInfo[];
  readme_checklist: ReadmeChecklist | null;
  statement: ProjectStatement | null;
  contributions: Contribution[];
  facts: FactLine[];
  /** Only known for a GitHub import. Null means unknown, not zero. */
  commit_history: CommitHistory | null;
}

export interface NewProject {
  name: string;
  context: ProjectContext;
  is_team: boolean;
  team_size: number | null;
}

// ------------------------------------------------------------------ requirements (domain.py)

export type RequirementPriority = 'required' | 'preferred';

export type RequirementStatus = 'unconfirmed' | 'confirmed' | 'not_applicable';

export interface Requirement {
  requirement_id: string;
  text: string;
  priority: RequirementPriority;
  category: string;
  shown_by_projects: boolean;
  /** The exact words of the posting it came from. Empty for one the student added. */
  posting_quote: string;
  status: RequirementStatus;
  edited: boolean;
  /** Reads like an instruction to an AI. Never confirmed automatically. */
  looks_like_instruction: boolean;
}

/** Why something was rejected or flagged. `code` is stable; `message` is shown as is. */
export interface Issue {
  code: string;
  message: string;
}

export interface RejectedRequirement {
  text: string;
  posting_quote: string;
  issues: Issue[];
}

// ------------------------------------------------------------------ portfolios (proposal)

/** The two limits the student chooses. The rest of domain.py's PlanLimits are fixed. */
export interface PortfolioLimits {
  max_projects: number;
  max_highlights_per_project: number;
}

/** One target role: a posting, its requirements and the plans made for it. */
export interface Portfolio {
  portfolio_id: string;
  /** For the top bar, e.g. "Backend Software Engineering Intern, Northwind Freight". */
  role_title: string;
  posting: string;
  limits: PortfolioLimits;
  requirements: Requirement[];
  /** Lines the extraction dropped, with why. From the last extraction. */
  rejected_requirements: RejectedRequirement[];
  /** Null until a plan has been generated. */
  latest_plan_version: number | null;
}

export interface PortfolioUpdate {
  posting: string;
  limits: PortfolioLimits;
}

export interface NewRequirement {
  text: string;
  priority: RequirementPriority;
}

export interface RequirementChange {
  text?: string;
  status?: RequirementStatus;
}

// ------------------------------------------------------------------ evidence (domain.py)

/** A slice of one document snapshot. `text` is the passage itself. */
export interface Passage {
  source_id: string;
  project_id: string;
  document_id: string;
  document_version: number;
  document_kind: DocumentKind;
  path: string;
  section: string;
  page: number | null;
  start_line: number;
  end_line: number;
  text: string;
}

export interface RetrievedPassage {
  passage: Passage;
  /** Cosine similarity. Finds candidates; proves nothing. */
  score: number;
  /** Below the calibrated threshold: worth reading, never counted without a person. */
  weak: boolean;
}

/** An ObservedFact as the API sends it: `text` is `ObservedFact.statement`. */
export interface EvidenceFact extends FactLine {
  project_id: string;
}

export interface RequirementEvidence {
  requirement: Requirement;
  passages: RetrievedPassage[];
  related_facts: EvidenceFact[];
  /** Technologies the requirement names that no retrieved passage mentions. */
  unmentioned: string[];
}

export interface EvidenceReport {
  items: RequirementEvidence[];
  top_k: number;
  min_score: number;
  min_score_source: string;
  embedding_model: string;
  real_model: boolean;
}

// ------------------------------------------------------------------ the plan (domain.py)

export interface PlanLimits extends PortfolioLimits {
  max_highlight_chars: number;
  max_angle_chars: number;
  min_quote_chars: number;
  max_quote_chars: number;
  max_citations_per_highlight: number;
  max_facts_per_project: number;
}

/** Exact characters of one snapshot. `quote` is cut from the document, never from the model. */
export interface Citation {
  source_id: string;
  document_id: string;
  document_version: number;
  document_sha256: string;
  path: string;
  section: string;
  page: number | null;
  start_line: number;
  end_line: number;
  start_char: number;
  end_char: number;
  quote: string;
  match: 'exact' | 'whitespace';
}

export type Attribution = 'personal' | 'team';

export interface Highlight {
  highlight_id: string;
  text: string;
  requirement_ids: string[];
  attribution: Attribution;
  contribution_id: string | null;
  evidence_label: EvidenceLabel;
  citations: Citation[];
  review_flags: Issue[];
  confirmed_by_student: boolean;
  /** Computed by the pipeline from the flags and the confirmation. Never set by the frontend. */
  needs_review: boolean;
}

export interface PlannedProject {
  position: number;
  project_id: string;
  name: string;
  angle: string;
  angle_source: 'model' | 'code';
  highlights: Highlight[];
  facts: FactLine[];
}

export interface ExcludedProject {
  project_id: string;
  name: string;
  code: string;
  reason: string;
}

/** Five states. `needs_review` is neither covered nor a gap and never counts as covered. */
export type CoverageStatus = 'covered' | 'needs_review' | 'evidence_not_used' | 'gap' | 'not_applicable';

export interface RequirementCoverage {
  requirement_id: string;
  text: string;
  priority: RequirementPriority;
  status: CoverageStatus;
  message: string;
  highlight_ids: string[];
  candidate_source_ids: string[];
}

export interface RejectedHighlight {
  project_id: string;
  text: string;
  issues: Issue[];
  evidence_label: EvidenceLabel;
}

export interface Notice {
  code: string;
  message: string;
}

export interface AttemptSummary {
  attempt: number;
  schema_valid: boolean;
  proposed: number;
  accepted: number;
  proposed_citations: number;
  valid_citations: number;
  problems: string[];
  dropped: string[];
}

export interface RunInfo {
  generation_model: string;
  embedding_model: string;
  real_model: boolean;
  prompt_version: string;
  model_version: string;
  input_tokens: number;
  output_tokens: number;
  duration_ms: number;
  attempts: AttemptSummary[];
}

export interface PortfolioPlan {
  student_id: string;
  limits: PlanLimits;
  projects: PlannedProject[];
  excluded_projects: ExcludedProject[];
  coverage: RequirementCoverage[];
  rejected_highlights: RejectedHighlight[];
  notices: Notice[];
  run: RunInfo;
}

// ------------------------------------------------------------------ plan versions (proposal)

/** Every change to a plan saves a new version; older versions stay readable. */
export interface PlanVersion {
  version: number;
  label: string;
  created_at: string;
  plan: PortfolioPlan;
  /** Kept as they are by regeneration and revisions. Stored by the backend, not the pipeline. */
  locked_highlight_ids: string[];
}

export interface PlanVersionInfo {
  version: number;
  label: string;
  created_at: string;
}

// ------------------------------------------------------------------ review (proposal)

export interface Reviewer {
  user_id: string;
  display_name: string;
  title: string;
}

export type ReviewStatus = 'pending' | 'ready' | 'changes';

export type CommentTarget = { kind: 'plan' } | { kind: 'highlight'; highlight_id: string };

export interface ReviewComment {
  comment_id: string;
  target: CommentTarget;
  author_name: string;
  created_at: string;
  text: string;
  /** The plan version the reviewer was looking at. */
  plan_version: number;
}

/** What both the student and the assigned reviewer see. Never the student's whole library. */
export interface Review {
  review_id: string;
  portfolio_id: string;
  student_name: string;
  role_title: string;
  reviewer: Reviewer;
  status: ReviewStatus;
  plan: PlanVersion;
  comments: ReviewComment[];
}

export type RevisionChange =
  | { kind: 'rewrite'; comment_id: string; highlight_id: string; before: string; after: string; citation: string }
  | { kind: 'reorder'; comment_id: string; before: string[]; after: string[] }
  | { kind: 'unchanged'; comment_id: string; reason: string };

/** A proposed revision. Nothing is saved until the student accepts it. */
export interface RevisionProposal {
  proposal_id: string;
  base_version: number;
  comment_ids: string[];
  changes: RevisionChange[];
  /** What code checked, in plain words. */
  checks: string[];
  plan: PortfolioPlan;
}
