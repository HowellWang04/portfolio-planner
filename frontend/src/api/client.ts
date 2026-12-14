/*
 * Every call the frontend makes goes through `api`. Two implementations share one interface:
 * - `mock` (the default until the backend runs): in-memory demo data, no network;
 * - `http`: the FastAPI backend under /api.
 * Set VITE_API_MODE=http to use the backend.
 */
export { ApiError } from './errors';
import { httpApi } from './http';
import { mockApi } from './mock';
import type {
  CommentTarget,
  Contribution,
  ContributionMark,
  DocumentInfo,
  EvidenceReport,
  Me,
  NewProject,
  NewRequirement,
  PlanVersion,
  PlanVersionInfo,
  Portfolio,
  PortfolioUpdate,
  ProjectDetail,
  ProjectStatement,
  ProjectSummary,
  Requirement,
  RequirementChange,
  Review,
  ReviewComment,
  Reviewer,
  ReviewStatus,
  RevisionProposal,
  Role,
} from './types';

export interface Api {
  getMe(): Promise<Me>;
  /** Sign in with a demo account; returns the same JSON as getMe. 401 for a wrong account or password. */
  login(userId: string, password: string): Promise<Me>;
  logout(): Promise<void>;
  listProjects(): Promise<ProjectSummary[]>;
  getProject(projectId: string): Promise<ProjectDetail>;
  createProject(input: NewProject): Promise<ProjectSummary>;
  uploadDocument(projectId: string, file: File): Promise<DocumentInfo>;
  /** Adds one part of a team project, in the student's words. It starts unmarked. 409 for a solo project. */
  addContribution(projectId: string, text: string): Promise<Contribution>;
  setContributionMark(projectId: string, contributionId: string, mark: ContributionMark): Promise<void>;
  saveStatement(projectId: string, statement: ProjectStatement): Promise<void>;

  // Screen 2: role and evidence
  listPortfolios(): Promise<Portfolio[]>;
  createPortfolio(input: PortfolioUpdate): Promise<Portfolio>;
  updatePortfolio(portfolioId: string, input: PortfolioUpdate): Promise<Portfolio>;
  /** Runs the model on the saved posting. Every requirement comes back unconfirmed. */
  extractRequirements(portfolioId: string): Promise<Portfolio>;
  addRequirement(portfolioId: string, input: NewRequirement): Promise<Requirement>;
  changeRequirement(portfolioId: string, requirementId: string, change: RequirementChange): Promise<Requirement>;
  getEvidence(portfolioId: string): Promise<EvidenceReport>;

  // Screen 3: portfolio plan. Each change returns the new version.
  /** The latest version, or null before the first plan. */
  getPlan(portfolioId: string): Promise<PlanVersion | null>;
  listPlanVersions(portfolioId: string): Promise<PlanVersionInfo[]>;
  /** Generates a new version. Locked highlights stay as they are. */
  generatePlan(portfolioId: string): Promise<PlanVersion>;
  /** One highlight at a time, on purpose: there is no "confirm all". */
  confirmHighlight(portfolioId: string, highlightId: string): Promise<PlanVersion>;
  editHighlight(portfolioId: string, highlightId: string, text: string): Promise<PlanVersion>;
  lockHighlight(portfolioId: string, highlightId: string, locked: boolean): Promise<PlanVersion>;

  // Screen 4: review and revisions
  listReviewers(): Promise<Reviewer[]>;
  requestReview(portfolioId: string, reviewerId: string): Promise<Review>;
  /** The student's view of the review of their portfolio, or null if none was requested. */
  getReview(portfolioId: string): Promise<Review | null>;
  /** The reviewer's assigned plans. */
  listAssignedReviews(): Promise<Review[]>;
  addComment(reviewId: string, target: CommentTarget, text: string): Promise<ReviewComment>;
  setReviewStatus(reviewId: string, status: Exclude<ReviewStatus, 'pending'>): Promise<void>;
  /** Asks the model for a revision limited to these comments. Nothing is saved. */
  proposeRevision(portfolioId: string, commentIds: string[]): Promise<RevisionProposal>;
  acceptRevision(portfolioId: string, proposalId: string): Promise<PlanVersion>;
  rejectRevision(portfolioId: string, proposalId: string): Promise<void>;
}

/** What the demo model does on the next generation or revision. */
export type DemoOutcome = 'normal' | 'timeout' | 'invalid';

/** Demo-only controls. Present only in mock mode. */
export interface ResetOptions {
  /** Start as a student who has projects but no portfolio yet, as on a first visit. */
  noPortfolio?: boolean;
}

export interface DemoControls {
  setRole(role: Role): void;
  reset(options?: ResetOptions): void;
  getNextOutcome(): DemoOutcome;
  setNextOutcome(outcome: DemoOutcome): void;
}

export const isMockMode = import.meta.env.VITE_API_MODE !== 'http';

export const api: Api = isMockMode ? mockApi : httpApi;

export const demo: DemoControls | null = isMockMode ? mockApi : null;
