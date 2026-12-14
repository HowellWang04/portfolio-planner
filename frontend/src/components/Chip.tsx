import type { ContributionMark, EvidenceLabel } from '../api/types';

type Tone = 'observed' | 'self' | 'team' | 'mine' | 'unmarked' | 'bad' | 'review' | 'lock';

export function Chip({ tone, children }: { tone: Tone; children: string }) {
  return <span className={`chip chip-${tone}`}>{children}</span>;
}

const LABELS: Record<EvidenceLabel, [string, Tone]> = {
  'code-observed': ['Code-observed', 'observed'],
  'self-reported': ['Self-reported', 'self'],
  unsupported: ['Unsupported', 'bad'],
};

/** How a piece of evidence was obtained. Set by the backend from its source, never by a model. */
export function EvidenceChip({ label }: { label: EvidenceLabel }) {
  const [text, tone] = LABELS[label];
  return <Chip tone={tone}>{text}</Chip>;
}

const WHO: Record<ContributionMark | 'solo', [string, Tone]> = {
  mine: ['Marked as your work', 'mine'],
  solo: ['Solo project', 'mine'],
  shared: ['Shared team work', 'team'],
  not_sure: ['Not sure who did it', 'unmarked'],
  unmarked: ['Your part not marked', 'unmarked'],
};

/** Whose work a passage or highlight describes, from the student's own marks. */
export function WhoChip({ who }: { who: ContributionMark | 'solo' }) {
  const [text, tone] = WHO[who];
  return <Chip tone={tone}>{text}</Chip>;
}
