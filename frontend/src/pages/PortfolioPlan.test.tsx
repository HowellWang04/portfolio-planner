import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { mockApi } from '../api/mock';
import { highlightCard, inCard, renderAt } from '../test/render';

const PID = 'northwind-backend';
const summary = () => screen.getByText(/covered,/);

describe('Portfolio plan', () => {
  it('shows the ranked projects, each highlight beside its cited source', async () => {
    renderAt('/plan');
    expect(await screen.findByText(/^Version 1, up to 3 projects/)).toBeInTheDocument();
    const ranked = within(document.querySelector('.plan-projects') as HTMLElement);
    const names = ranked.getAllByRole('heading', { level: 2 }).map(h => h.textContent);
    expect(names).toEqual(['Course Planner API', 'Raft Key-Value Store', 'Campus Bike Rack Map']);
    expect(inCard('H2').getByText('docs/test-report.md')).toBeInTheDocument();
    expect(inCard('H2').getByText(/I wrote 42 pytest tests/)).toBeInTheDocument();
    expect(inCard('H3').getByText('Shared team work')).toBeInTheDocument();
  });

  it('keeps a flagged highlight out of the covered count until the student confirms it', async () => {
    const user = renderAt('/plan');
    await screen.findByText(/^Version 1/);
    expect(summary()).toHaveTextContent(
      '4 covered, 1 waiting for your review, 1 with evidence not used, 1 open gap, 1 not applicable.',
    );
    expect(inCard('H1').getByText('Needs your review')).toBeInTheDocument();
    expect(inCard('H1').getByText(/Shares no words with R1/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /confirm all/i })).not.toBeInTheDocument();

    await user.click(inCard('H1').getByRole('button', { name: 'I read the source: confirm H1' }));

    await waitFor(() => expect(screen.getByText(/^Version 2/)).toBeInTheDocument());
    expect(summary()).toHaveTextContent('5 covered, 1 with evidence not used, 1 open gap, 1 not applicable.');
    expect(inCard('H1').getByText('Confirmed by you')).toBeInTheDocument();
    // The flag stays visible after confirming.
    expect(inCard('H1').getByText(/Shares no words with R1/)).toBeInTheDocument();
  });

  it('lists what was dropped and why', async () => {
    const user = renderAt('/plan');
    await user.click(await screen.findByText('Show the 1 dropped highlight'));
    expect(screen.getByText(/Course Planner API: The same highlight is already listed\./)).toBeInTheDocument();
    expect(screen.getByText(/The model proposed 6 highlights\. 5 passed the checks and 1 was dropped\./)).toBeInTheDocument();
  });

  it('refuses an edit whose number is not in the cited passage, and keeps the plan', async () => {
    const user = renderAt('/plan');
    await screen.findByText(/^Version 1/);
    await user.click(inCard('H2').getByRole('button', { name: 'Edit' }));
    const box = inCard('H2').getByLabelText('Edit H2');
    await user.clear(box);
    await user.type(box, 'Wrote 99 pytest tests for the enrollment rules.');
    await user.click(inCard('H2').getByRole('button', { name: 'Save highlight' }));

    expect(await inCard('H2').findByRole('alert')).toHaveTextContent('Not in the cited passage: 99.');
    expect((await mockApi.getPlan(PID))!.version).toBe(1);
  });

  it('saves a checked edit as a new version that waits for review again', async () => {
    const user = renderAt('/plan');
    await screen.findByText(/^Version 1/);
    await user.click(inCard('H2').getByRole('button', { name: 'Edit' }));
    const box = inCard('H2').getByLabelText('Edit H2');
    await user.clear(box);
    await user.type(box, 'Wrote 42 pytest tests for seat limits, prerequisites and waitlist order.');
    await user.click(inCard('H2').getByRole('button', { name: 'Save highlight' }));

    await waitFor(() => expect(screen.getByText(/^Version 2/)).toBeInTheDocument());
    expect(inCard('H2').getByText('Wrote 42 pytest tests for seat limits, prerequisites and waitlist order.')).toBeInTheDocument();
    expect(inCard('H2').getByText('Needs your review')).toBeInTheDocument();
    expect(summary()).toHaveTextContent('3 covered, 2 waiting for your review');
  });

  it('keeps a locked highlight when the plan is regenerated', async () => {
    const user = renderAt('/plan');
    await screen.findByText(/^Version 1/);
    await user.click(inCard('H2').getByRole('button', { name: 'Edit' }));
    const box = inCard('H2').getByLabelText('Edit H2');
    await user.clear(box);
    await user.type(box, 'Wrote 42 pytest tests for the enrollment rules.');
    await user.click(inCard('H2').getByRole('button', { name: 'Save highlight' }));
    await waitFor(() => expect(screen.getByText(/^Version 2/)).toBeInTheDocument());

    await user.click(inCard('H2').getByRole('button', { name: 'Lock' }));
    await waitFor(() => expect(inCard('H2').getByRole('button', { name: 'Locked' })).toBeInTheDocument());
    expect(inCard('H2').getByRole('button', { name: 'Edit' })).toBeDisabled();

    await user.click(screen.getByRole('button', { name: 'Regenerate unlocked highlights' }));
    await waitFor(() => expect(screen.getByText(/^Version 4/)).toBeInTheDocument());
    expect(inCard('H2').getByText('Wrote 42 pytest tests for the enrollment rules.')).toBeInTheDocument();
    expect(inCard('H2').getByText('Locked', { selector: '.chip' })).toBeInTheDocument();
  });

  it('explains a model timeout and keeps the current version', async () => {
    mockApi.setNextOutcome('timeout');
    const user = renderAt('/plan');
    await screen.findByText(/^Version 1/);
    await user.click(screen.getByRole('button', { name: 'Regenerate unlocked highlights' }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('The model did not answer within 30 seconds. Nothing changed: version 1 is still your plan.');
    expect(within(alert).getByRole('button', { name: 'Try again' })).toBeInTheDocument();
    expect(highlightCard('H1')).toBeInTheDocument();
  });

  it('says why a project is left out and links to the fix', async () => {
    renderAt('/plan');
    const reason = await screen.findByText(/Team project with no part marked Mine/);
    const link = within(reason.closest('li')!).getByRole('link', { name: 'Mark your part' });
    expect(link).toHaveAttribute('href', '/projects?project=dorm-energy');
  });
});

describe('Regenerating after the limits change', () => {
  const setLimits = async (max_projects: number, max_highlights_per_project: number) => {
    const p = (await mockApi.listPortfolios())[0];
    await mockApi.updatePortfolio(PID, { posting: p.posting, limits: { max_projects, max_highlights_per_project } });
  };
  const ranked = () => within(document.querySelector('.plan-projects') as HTMLElement);
  const regenerate = async (user: ReturnType<typeof renderAt>) => {
    await user.click(await screen.findByRole('button', { name: 'Regenerate unlocked highlights' }));
  };

  it('keeps the project of a locked highlight, even when it is not ranked first', async () => {
    await mockApi.lockHighlight(PID, 'H4', true);
    await setLimits(1, 3);
    const user = renderAt('/plan');
    await regenerate(user);

    await waitFor(() => expect(screen.getByText(/^Version 3, up to 1 projects/)).toBeInTheDocument());
    expect(ranked().getAllByRole('heading', { level: 2 }).map(h => h.textContent)).toEqual(['Raft Key-Value Store']);
    expect(inCard('H4').getByText('Locked', { selector: '.chip' })).toBeInTheDocument();
    expect(screen.getByText(/Course Planner API\./).closest('li')).toHaveTextContent('the plan already has your limit of 1 projects');
  });

  it('keeps a locked highlight that is not first in its project', async () => {
    await mockApi.lockHighlight(PID, 'H3', true);
    await setLimits(3, 1);
    const user = renderAt('/plan');
    await regenerate(user);

    await waitFor(() => expect(screen.getByText(/^Version 3/)).toBeInTheDocument());
    const plan = (await mockApi.getPlan(PID))!.plan;
    expect(plan.projects.find(p => p.project_id === 'course-planner')!.highlights.map(h => h.highlight_id)).toEqual(['H3']);
    expect(plan.rejected_highlights.filter(r => r.issues[0].code === 'HIGHLIGHT_LIMIT')).toHaveLength(2);
  });

  it('refuses when the locked highlights do not fit, and changes nothing', async () => {
    await mockApi.lockHighlight(PID, 'H4', true);
    await mockApi.lockHighlight(PID, 'H5', true);
    await setLimits(1, 3);
    const user = renderAt('/plan');
    await regenerate(user);

    expect(await screen.findByRole('alert')).toHaveTextContent('You locked highlights in 2 projects, but the limit is 1.');
    expect(screen.getByRole('link', { name: 'Change the requirements or limits' })).toHaveAttribute('href', '/evidence');
    expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument();
    expect((await mockApi.getPlan(PID))!.version).toBe(3);
  });

  it('does not count a requirement as covered by a highlight the new plan left out', async () => {
    await setLimits(1, 3);
    const user = renderAt('/plan');
    await regenerate(user);

    await waitFor(() => expect(screen.getByText(/^Version 2, up to 1 projects/)).toBeInTheDocument());
    expect(summary()).toHaveTextContent('2 covered, 1 waiting for your review, 3 with evidence not used, 1 open gap, 1 not applicable.');
    expect(screen.queryByText(/Supported by H4|Supported by H5/)).not.toBeInTheDocument();
    const coverage = (await mockApi.getPlan(PID))!.plan.coverage;
    expect(coverage.filter(c => c.requirement_id === 'R5' || c.requirement_id === 'R6').map(c => [c.status, c.highlight_ids])).toEqual([
      ['evidence_not_used', []],
      ['evidence_not_used', []],
    ]);
  });
});
