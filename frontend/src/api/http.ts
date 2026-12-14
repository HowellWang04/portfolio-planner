/*
 * The real backend. Paths follow the draft API table in docs/spec.md; change both together.
 * The session cookie is sent with every request; the server checks the role on each one.
 */
import type { Api } from './client';
import { ApiError } from './errors';
import { sessionEnded } from './sessionEvents';

const BASE = '/api';
const GATEWAY_STATUSES = new Set([502, 503, 504]);
export const NOT_RESPONDING = 'The server is not responding right now. Try again in a minute.';

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !(init.body instanceof FormData)) headers.set('Content-Type', 'application/json');

  let response: Response;
  try {
    response = await fetch(`${BASE}${path}`, { ...init, headers, credentials: 'include' });
  } catch {
    throw new ApiError(0, 'Could not reach the server. Check your connection and try again.');
  }

  if (!response.ok) {
    // Without a `detail`, the answer came from the web server in front of the backend, not
    // from the backend: a 502, 503 or 504 then means the backend is down or restarting.
    let message = GATEWAY_STATUSES.has(response.status) ? NOT_RESPONDING : `The server answered ${response.status}.`;
    try {
      const body = await response.json();
      // FastAPI puts errors in `detail`, either a string or a list of validation problems.
      if (typeof body?.detail === 'string') message = body.detail;
      else if (Array.isArray(body?.detail) && body.detail[0]?.msg) message = body.detail[0].msg;
    } catch {
      /* Not JSON: keep the generic message. */
    }
    // The session ended while the app was open. GET /me and sign-in answer 401 as part of
    // signing in, so they are left to the session to handle.
    if (response.status === 401 && path !== '/me' && path !== '/login') sessionEnded();
    throw new ApiError(response.status, message);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

const json = (method: string, body: unknown): RequestInit => ({ method, body: JSON.stringify(body) });
const id = encodeURIComponent;

export const httpApi: Api = {
  getMe: () => request('/me'),
  login: (userId, password) => request('/login', json('POST', { user_id: userId, password })),
  logout: () => request('/logout', { method: 'POST' }),
  listProjects: () => request('/projects'),
  getProject: projectId => request(`/projects/${id(projectId)}`),
  createProject: input => request('/projects', json('POST', input)),
  uploadDocument: (projectId, file) => {
    const form = new FormData();
    form.append('file', file);
    return request(`/projects/${id(projectId)}/documents`, { method: 'POST', body: form });
  },
  addContribution: (projectId, text) =>
    request(`/projects/${id(projectId)}/contributions`, json('POST', { text })),
  setContributionMark: (projectId, contributionId, mark) =>
    request(`/projects/${id(projectId)}/contributions/${id(contributionId)}`, json('PUT', { mark })),
  saveStatement: (projectId, statement) =>
    request(`/projects/${id(projectId)}/statement`, json('PUT', statement)),

  listPortfolios: () => request('/portfolios'),
  createPortfolio: input => request('/portfolios', json('POST', input)),
  updatePortfolio: (portfolioId, input) => request(`/portfolios/${id(portfolioId)}`, json('PUT', input)),
  extractRequirements: portfolioId =>
    request(`/portfolios/${id(portfolioId)}/requirements/extract`, { method: 'POST' }),
  addRequirement: (portfolioId, input) =>
    request(`/portfolios/${id(portfolioId)}/requirements`, json('POST', input)),
  changeRequirement: (portfolioId, requirementId, change) =>
    request(`/portfolios/${id(portfolioId)}/requirements/${id(requirementId)}`, json('PATCH', change)),
  getEvidence: portfolioId => request(`/portfolios/${id(portfolioId)}/evidence`),

  getPlan: async portfolioId => {
    try {
      return await request(`/portfolios/${id(portfolioId)}/plan`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return null;
      throw e;
    }
  },
  listPlanVersions: portfolioId => request(`/portfolios/${id(portfolioId)}/plan/versions`),
  generatePlan: portfolioId => request(`/portfolios/${id(portfolioId)}/plan`, { method: 'POST' }),
  confirmHighlight: (portfolioId, highlightId) =>
    request(`/portfolios/${id(portfolioId)}/plan/confirm`, json('POST', { highlight_ids: [highlightId] })),
  editHighlight: (portfolioId, highlightId, text) =>
    request(`/portfolios/${id(portfolioId)}/plan/highlights/${id(highlightId)}`, json('PATCH', { text })),
  lockHighlight: (portfolioId, highlightId, locked) =>
    request(`/portfolios/${id(portfolioId)}/plan/highlights/${id(highlightId)}/lock`, json('PUT', { locked })),

  listReviewers: () => request('/reviewers'),
  requestReview: (portfolioId, reviewerId) =>
    request(`/portfolios/${id(portfolioId)}/review`, json('PUT', { reviewer_id: reviewerId })),
  getReview: async portfolioId => {
    try {
      return await request(`/portfolios/${id(portfolioId)}/review`);
    } catch (e) {
      if (e instanceof ApiError && e.status === 404) return null;
      throw e;
    }
  },
  listAssignedReviews: () => request('/reviews'),
  addComment: (reviewId, target, text) =>
    request(`/reviews/${id(reviewId)}/comments`, json('POST', { target, text })),
  setReviewStatus: (reviewId, status) => request(`/reviews/${id(reviewId)}/status`, json('PUT', { status })),
  proposeRevision: (portfolioId, commentIds) =>
    request(`/portfolios/${id(portfolioId)}/revisions`, json('POST', { comment_ids: commentIds })),
  acceptRevision: (portfolioId, proposalId) =>
    request(`/portfolios/${id(portfolioId)}/revisions/${id(proposalId)}/accept`, { method: 'POST' }),
  rejectRevision: (portfolioId, proposalId) =>
    request(`/portfolios/${id(portfolioId)}/revisions/${id(proposalId)}`, { method: 'DELETE' }),
};
