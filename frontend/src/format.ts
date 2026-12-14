import type { CoverageStatus, ProjectSummary, RequirementCoverage } from './api/types';

export const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

/** "Course project, team of 3", "Course project, pair", "Personal project, solo". */
export function projectKind(p: Pick<ProjectSummary, 'context' | 'is_team' | 'team_size'>): string {
  const context = p.context === 'course' ? 'Course project' : 'Personal project';
  if (!p.is_team) return `${context}, solo`;
  if (p.team_size === 2) return `${context}, pair`;
  return p.team_size ? `${context}, team of ${p.team_size}` : `${context}, team`;
}

export function projectOrigin(p: Pick<ProjectSummary, 'origin'>): string {
  switch (p.origin) {
    case 'github':
      return 'Public GitHub import (extension)';
    case 'statement':
      return 'Project statement, no README';
    default:
      return 'Uploaded files';
  }
}

/** Where a passage or citation sits in its document, worded like domain.py `Passage.location`. */
export function location(p: { page: number | null; section: string; start_line: number; end_line: number }): string {
  const lines = p.start_line === p.end_line ? `line ${p.start_line}` : `lines ${p.start_line}–${p.end_line}`;
  return [p.page ? `page ${p.page}` : '', p.section, lines].filter(Boolean).join(', ');
}

export function coverageSummary(rows: RequirementCoverage[]): string {
  const count = (s: CoverageStatus) => rows.filter(r => r.status === s).length;
  const parts = [
    `${count('covered')} covered`,
    count('needs_review') ? `${count('needs_review')} waiting for your review` : '',
    count('evidence_not_used') ? `${count('evidence_not_used')} with evidence not used` : '',
    plural(count('gap'), 'open gap', 'open gaps'),
    count('not_applicable') ? `${count('not_applicable')} not applicable` : '',
  ];
  return `${parts.filter(Boolean).join(', ')}.`;
}
