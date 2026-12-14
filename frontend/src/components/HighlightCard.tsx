import type { ReactNode } from 'react';
import type { Highlight } from '../api/types';
import { Chip, EvidenceChip } from './Chip';
import { location } from '../format';
import { Slip } from './Slip';

/**
 * One highlight beside the exact passage it cites. Used by the student's plan and the
 * reviewer's view, so both see the same review state (spec: "A reviewer should see the same
 * state as the student").
 */
export function HighlightCard({
  highlight: h,
  locked,
  ownerName,
  children,
}: {
  highlight: Highlight;
  locked: boolean;
  /** Whose confirmation is pending, for the reviewer's wording. Omit for the student. */
  ownerName?: string;
  /** Actions or comments, under the text. */
  children?: ReactNode;
}) {
  const waiting = ownerName ? `Not confirmed by ${ownerName} yet` : 'Needs your review';
  return (
    <li
      className={`hl${locked ? ' is-locked' : ''}${h.needs_review ? ' needs-review' : ''}`}
      aria-label={`Highlight ${h.highlight_id}`}
    >
      <div className="hl-main">
        <p className="hl-text">{h.text}</p>
        <div className="hl-meta">
          <span className="req-tag">{h.highlight_id}</span>
          <EvidenceChip label={h.evidence_label} />
          {h.attribution === 'team' ? (
            <Chip tone="team">Shared team work</Chip>
          ) : (
            <Chip tone="mine">Your own part</Chip>
          )}
          {h.needs_review && <Chip tone="review">{waiting}</Chip>}
          {h.confirmed_by_student && <Chip tone="observed">{ownerName ? `Confirmed by ${ownerName}` : 'Confirmed by you'}</Chip>}
          {locked && <Chip tone="lock">Locked</Chip>}
          <span className="hint">Supports {h.requirement_ids.join(', ')}</span>
        </div>
        {h.review_flags.length > 0 && (
          <ul className="hl-flags" aria-label={`Why ${h.highlight_id} is flagged`}>
            {h.review_flags.map(f => (
              <li key={f.code}>{f.message}</li>
            ))}
          </ul>
        )}
        {children}
      </div>
      <div className="hl-sources">
        {h.citations.map(c => (
          <Slip key={`${c.source_id}-${c.start_char}`} path={c.path} where={location(c)} text={c.quote} marked />
        ))}
      </div>
    </li>
  );
}
