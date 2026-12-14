/*
 * Mock mode: the demo data in memory, with a short delay so loading states show.
 * Nothing leaves the browser. It behaves like the backend should, including errors,
 * so screens can be built and tested before the backend exists.
 */
import type { Api, DemoControls } from './client';
import { DEMO_PROJECTS, DEMO_REVIEWER, DEMO_STUDENT, type DemoProject } from './demoData';
import { ApiError } from './errors';
import type { DocumentInfo, Me, ProjectDetail, ProjectSummary } from './types';
import { classifyUpload } from '../upload';
import { getOutcome, resetWorkflow, setOutcome, workflowApi } from './mockWorkflow';
import { sessionEnded } from './sessionEvents';

const isTest = import.meta.env.MODE === 'test';
const LATENCY_MS = isTest ? 0 : 200;
const INDEXING_MS = isTest ? 0 : 1500;

interface Store {
  /** Null after sign-out. The demo starts signed in as Riley, and only http mode shows sign-out. */
  me: Me | null;
  projects: DemoProject[];
  /** document_id → when indexing finishes (ms since epoch). */
  indexing: Map<string, number>;
  nextId: number;
}

let store: Store = freshStore();

function freshStore(): Store {
  return { me: DEMO_STUDENT, projects: structuredClone(DEMO_PROJECTS), indexing: new Map(), nextId: 1 };
}

const wait = () => new Promise(resolve => setTimeout(resolve, LATENCY_MS));

/** Who is signed in. Like the backend, any call without a session answers 401. */
function currentUser(): Me {
  if (!store.me) {
    sessionEnded();
    throw new ApiError(401, 'Sign in to continue.');
  }
  return store.me;
}

const DEMO_ACCOUNTS = [DEMO_STUDENT, DEMO_REVIEWER];

function requireStudent() {
  if (currentUser().role !== 'student') {
    throw new ApiError(403, 'Only the student can open their project library.');
  }
}

function findProject(projectId: string): DemoProject {
  const project = store.projects.find(p => p.project_id === projectId);
  if (!project) throw new ApiError(404, 'This project does not exist or is not yours.');
  return project;
}

/** Finish any indexing whose time has come, as the backend's worker would. */
function settleIndexing(project: DemoProject) {
  const now = Date.now();
  for (const doc of project.documents) {
    const readyAt = store.indexing.get(doc.document_id);
    if (doc.status === 'indexing' && readyAt !== undefined && readyAt <= now) {
      doc.status = doc.kind === 'manifest' ? 'manifest' : 'used';
      store.indexing.delete(doc.document_id);
    }
  }
}

function summary(project: DemoProject): ProjectSummary {
  const { documents: _d, readme_checklist, statement: _s, contributions, facts: _f, commit_history: _c, ...rest } =
    project;
  return {
    ...rest,
    readme_sections_found: readme_checklist ? Object.values(readme_checklist).filter(Boolean).length : null,
    unmarked_contributions: project.is_team ? contributions.filter(c => c.mark === 'unmarked').length : 0,
  };
}

function detail(project: DemoProject): ProjectDetail {
  return structuredClone({ ...project, ...summary(project) });
}

function slug(text: string) {
  const base = text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40);
  return `${base || 'project'}-${store.nextId++}`;
}

export const mockApi: Api & DemoControls = {
  ...workflowApi(currentUser),

  async getMe() {
    await wait();
    if (!store.me) throw new ApiError(401, 'Sign in to continue.');
    return { ...store.me };
  },

  // The demo holds no secret, so any password is accepted; the account must exist.
  async login(userId, password) {
    await wait();
    const account = DEMO_ACCOUNTS.find(a => a.user_id === userId);
    if (!account || !password) throw new ApiError(401, 'Wrong account or password.');
    store.me = account;
    return { ...account };
  },

  async logout() {
    await wait();
    store.me = null;
  },

  async listProjects() {
    await wait();
    requireStudent();
    store.projects.forEach(settleIndexing);
    return store.projects.map(summary);
  },

  async getProject(projectId) {
    await wait();
    requireStudent();
    const project = findProject(projectId);
    settleIndexing(project);
    return detail(project);
  },

  async createProject(input) {
    await wait();
    requireStudent();
    const name = input.name.trim();
    if (!name) throw new ApiError(422, 'A project needs a name.');
    if (name.length > 200) throw new ApiError(422, 'Keep the name under 200 characters.');
    if (input.is_team && (!input.team_size || input.team_size < 2 || input.team_size > 50)) {
      throw new ApiError(422, 'A team has 2 to 50 people.');
    }
    const project: DemoProject = {
      project_id: slug(name),
      name,
      context: input.context,
      is_team: input.is_team,
      team_size: input.is_team ? input.team_size : null,
      origin: 'upload',
      documents: [],
      readme_checklist: null,
      statement: null,
      contributions: [],
      facts: [],
      commit_history: null,
    };
    store.projects.push(project);
    return summary(project);
  },

  async uploadDocument(projectId, file) {
    await wait();
    requireStudent();
    const project = findProject(projectId);
    const check = classifyUpload(file);
    if (!check.ok) throw new ApiError(422, check.message);

    // Uploading the same path again is a new version; the old one stays for older plans.
    const previous = project.documents.filter(d => d.path === file.name);
    const version = previous.reduce((max, d) => Math.max(max, d.version), 0) + 1;
    project.documents = project.documents.filter(d => d.path !== file.name);

    const doc: DocumentInfo = {
      document_id: `upload-${store.nextId++}`,
      path: file.name,
      kind: check.kind,
      version,
      status: 'indexing',
    };
    project.documents.push(doc);
    store.indexing.set(doc.document_id, Date.now() + INDEXING_MS);
    if (check.kind === 'readme' && !project.readme_checklist) {
      // The real backend reads the README to fill this in; the demo cannot, so it marks none.
      project.readme_checklist = { purpose: false, role: false, tech: false, results: false, run: false };
    }
    return { ...doc };
  },

  async addContribution(projectId, text) {
    await wait();
    requireStudent();
    const project = findProject(projectId);
    if (!project.is_team) throw new ApiError(409, 'Only a team project is split into parts.');
    // One line, as the backend keeps it: a part goes into prompts.
    const line = text.split(/\s+/).filter(Boolean).join(' ');
    if (!line) throw new ApiError(422, 'Say in a few words what the part is.');
    if (line.length > 200) throw new ApiError(422, 'Keep the part under 200 characters.');
    const contribution = { contribution_id: `part-${store.nextId++}`, text: line, mark: 'unmarked' as const };
    project.contributions.push(contribution);
    return { ...contribution };
  },

  async setContributionMark(projectId, contributionId, mark) {
    await wait();
    requireStudent();
    const project = findProject(projectId);
    const contribution = project.contributions.find(c => c.contribution_id === contributionId);
    if (!contribution) throw new ApiError(404, 'This part of the project no longer exists.');
    contribution.mark = mark;
  },

  async saveStatement(projectId, statement) {
    await wait();
    requireStudent();
    const project = findProject(projectId);
    const fields = Object.values(statement);
    if (fields.some(value => value.length > 1000)) {
      throw new ApiError(422, 'Keep each answer under 1000 characters.');
    }
    project.statement = { ...statement };
  },

  setRole(role) {
    store.me = role === 'student' ? DEMO_STUDENT : DEMO_REVIEWER;
  },

  reset(options) {
    store = freshStore();
    resetWorkflow(options?.noPortfolio);
  },

  getNextOutcome: getOutcome,
  setNextOutcome: setOutcome,
};
