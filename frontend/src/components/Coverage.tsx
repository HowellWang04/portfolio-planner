import type { CoverageStatus, RequirementCoverage } from '../api/types';
import { coverageSummary } from '../format';

const LABEL: Record<CoverageStatus, [string, string]> = {
  covered: ['Covered', ''],
  needs_review: ['Waiting for your review', 'is-review'],
  evidence_not_used: ['Evidence found, not used', 'is-unused'],
  gap: ['Open gap', 'is-gap'],
  not_applicable: ['Not applicable', 'is-na'],
};

/**
 * One chip per requirement, as the pipeline reported it. `needs_review` is its own state and is
 * never counted as covered (spec: "Five coverage states, not four").
 */
export function CoverageStrip({ rows }: { rows: RequirementCoverage[] }) {
  return (
    <section aria-labelledby="cov-title" className="coverage-block">
      <h2 id="cov-title" className="visually-hidden">
        Requirement coverage
      </h2>
      <p className="hint">{coverageSummary(rows)}</p>
      <ul className="coverage">
        {rows.map(row => {
          const [text, cls] = LABEL[row.status];
          return (
            <li key={row.requirement_id} className={cls} title={`${row.text}. ${row.message}`}>
              <span className="req-tag">{row.requirement_id}</span>
              {text}
              {row.status === 'covered' && row.highlight_ids.length ? ` by ${row.highlight_ids.join(', ')}` : ''}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
