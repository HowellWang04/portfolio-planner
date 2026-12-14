/*
 * Demo data for mock mode. Projects, IDs and facts match eval/fixtures/libraries/riley, the
 * library the pipeline's evaluation and pipelineData.ts use; display details follow the mock-up.
 * Every person, project and file here is fictional.
 */
import type { Me, ProjectDetail } from './types';

export const DEMO_STUDENT: Me = {
  user_id: 'riley',
  display_name: 'Riley',
  role: 'student',
  title: 'demo student',
};

export const DEMO_REVIEWER: Me = {
  user_id: 'morgan',
  display_name: 'Morgan',
  role: 'reviewer',
  title: 'TA (demo account)',
};

/** Summary fields are derived from the detail, so they are left out here. */
export type DemoProject = Omit<ProjectDetail, 'readme_sections_found' | 'unmarked_contributions'>;

export const DEMO_PROJECTS: DemoProject[] = [
  {
    project_id: 'course-planner',
    name: 'Course Planner API',
    context: 'course',
    is_team: true,
    team_size: 3,
    origin: 'upload',
    documents: [
      { document_id: 'cp-readme', path: 'README.md', kind: 'readme', version: 1, status: 'used' },
      { document_id: 'cp-design', path: 'docs/design.md', kind: 'report', version: 1, status: 'used' },
      { document_id: 'cp-testreport', path: 'docs/test-report.md', kind: 'report', version: 1, status: 'used' },
      { document_id: 'cp-requirements', path: 'requirements.txt', kind: 'manifest', version: 1, status: 'manifest' },
      {
        document_id: 'cp-secrets',
        path: 'config/secrets.yaml',
        kind: null,
        version: 1,
        status: 'excluded',
        reason: 'Looks like a secrets file',
      },
    ],
    readme_checklist: { purpose: true, role: true, tech: true, results: true, run: true },
    statement: null,
    contributions: [
      { contribution_id: 'cp-endpoints', text: 'Enrollment and waitlist endpoints', mark: 'mine' },
      { contribution_id: 'cp-tests', text: 'pytest suite for the enrollment rules', mark: 'mine' },
      { contribution_id: 'cp-schema', text: 'Database schema for courses and sections', mark: 'shared' },
      { contribution_id: 'cp-cache', text: 'Load test and caching experiment', mark: 'not_sure' },
    ],
    facts: [
      fact('cp-f1', 'requirements.txt, line 1, declares the dependency fastapi ==0.115.0'),
      fact('cp-f2', 'requirements.txt, line 2, declares the dependency sqlalchemy ==2.0.36'),
      fact('cp-f3', 'requirements.txt, line 3, declares the dependency pymysql ==1.1.1'),
      fact('cp-f4', 'requirements.txt, line 4, declares the dependency pytest ==8.3.3'),
    ],
    commit_history: null,
  },
  {
    project_id: 'raft-kv',
    name: 'Raft Key-Value Store',
    context: 'course',
    is_team: true,
    team_size: 2,
    origin: 'upload',
    documents: [
      { document_id: 'rk-readme', path: 'README.md', kind: 'readme', version: 1, status: 'used' },
      {
        document_id: 'rk-report',
        path: 'final-report.pdf',
        kind: 'report',
        version: 1,
        status: 'used',
        note: 'text PDF, 9 pages',
      },
      { document_id: 'rk-gomod', path: 'go.mod', kind: 'manifest', version: 1, status: 'manifest' },
      {
        document_id: 'rk-diagram',
        path: 'raft-diagram.png',
        kind: null,
        version: 1,
        status: 'excluded',
        reason: 'Images are not read',
      },
    ],
    readme_checklist: { purpose: true, role: true, tech: true, results: true, run: false },
    statement: null,
    contributions: [
      { contribution_id: 'rk-election', text: 'Leader election', mark: 'mine' },
      { contribution_id: 'rk-log', text: 'Log replication', mark: 'mine' },
      { contribution_id: 'rk-snapshots', text: 'Snapshotting', mark: 'shared' },
      { contribution_id: 'rk-failure-tests', text: 'Debugging the failure tests', mark: 'shared' },
    ],
    facts: [fact('rk-f1', 'go.mod, line 3, declares the runtime Go 1.22')],
    commit_history: null,
  },
  {
    project_id: 'bike-rack-map',
    name: 'Campus Bike Rack Map',
    context: 'personal',
    is_team: false,
    team_size: null,
    origin: 'github',
    documents: [
      { document_id: 'br-readme', path: 'README.md', kind: 'readme', version: 1, status: 'used' },
      { document_id: 'br-package', path: 'package.json', kind: 'manifest', version: 1, status: 'manifest' },
      { document_id: 'br-compose', path: 'docker-compose.yml', kind: 'manifest', version: 1, status: 'manifest' },
      {
        document_id: 'br-modules',
        path: 'node_modules/',
        kind: null,
        version: 1,
        status: 'excluded',
        reason: 'Vendored dependencies',
      },
      {
        document_id: 'br-src',
        path: 'src/ source files',
        kind: null,
        version: 1,
        status: 'excluded',
        reason: 'Source code is not indexed',
      },
    ],
    readme_checklist: { purpose: true, role: true, tech: true, results: false, run: true },
    statement: null,
    contributions: [],
    facts: [
      fact('br-f1', 'package.json, line 5, declares the dependency leaflet ^1.9.4'),
      fact('br-f2', 'package.json, line 6, declares the dependency react ^18.3.1'),
      fact('br-f3', 'package.json, line 9, declares the dependency typescript ^5.6.3'),
      fact('br-f4', 'docker-compose.yml, line 2, declares the service web'),
      fact('br-f5', 'docker-compose.yml, line 6, declares the service api'),
    ],
    commit_history: { count: 64, branch: 'main' },
  },
  {
    project_id: 'dorm-energy',
    name: 'Dorm Energy Dashboard',
    context: 'course',
    is_team: true,
    team_size: 4,
    origin: 'upload',
    documents: [
      { document_id: 'de-readme', path: 'README.md', kind: 'readme', version: 1, status: 'used' },
      {
        document_id: 'de-notebook',
        path: 'analysis.ipynb',
        kind: null,
        version: 1,
        status: 'excluded',
        reason: 'Notebooks are not supported yet',
      },
    ],
    readme_checklist: { purpose: true, role: false, tech: true, results: false, run: false },
    statement: null,
    contributions: [
      { contribution_id: 'de-cleaning', text: 'Data cleaning script', mark: 'unmarked' },
      { contribution_id: 'de-database', text: 'PostgreSQL schema and queries', mark: 'unmarked' },
      { contribution_id: 'de-charts', text: 'Dashboard charts', mark: 'unmarked' },
    ],
    facts: [],
    commit_history: null,
  },
  {
    project_id: 'study-group-bot',
    name: 'Study Group Bot',
    context: 'personal',
    is_team: false,
    team_size: null,
    origin: 'statement',
    documents: [],
    readme_checklist: null,
    statement: {
      purpose: 'A Discord bot that schedules study sessions for a class server.',
      did: 'I wrote the whole bot in Python: a /schedule command and reminders stored in SQLite.',
      tech: 'Python, discord.py, SQLite',
      results: '',
    },
    contributions: [],
    facts: [],
    commit_history: null,
  },
];

function fact(fact_id: string, text: string) {
  return { fact_id, text, evidence_label: 'code-observed' as const };
}
