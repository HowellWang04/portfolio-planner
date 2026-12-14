import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { mockApi } from '../api/mock';
import { inCard, renderAt } from '../test/render';

const PID = 'northwind-backend';

describe('Review and revisions: student', () => {
  it('proposes a revision limited to the picked comments and saves it only on accept', async () => {
    const user = renderAt('/review');
    expect(await screen.findByText(/Morgan marked this plan/)).toHaveTextContent('Needs changes');
    await user.click(screen.getByLabelText(/Lead with the timeout detail/));
    await user.click(screen.getByLabelText(/I would lead with the Raft project/));
    await user.click(screen.getByRole('button', { name: 'Propose a revision' }));

    const proposal = within(await screen.findByRole('region', { name: 'Proposed revision, not saved' }));
    expect(proposal.getByText(/My part was leader election and log replication; my partner/, { selector: 'del' })).toBeInTheDocument();
    expect(proposal.getByText(/randomized timeouts between 150 and 300 milliseconds/, { selector: 'ins' })).toBeInTheDocument();
    expect(proposal.getByRole('heading', { name: 'After' }).nextElementSibling).toHaveTextContent(/^Raft Key-Value Store/);
    // Not saved yet.
    expect((await mockApi.getPlan(PID))!.version).toBe(1);

    await user.click(proposal.getByRole('button', { name: 'Accept and save as version 2' }));
    await waitFor(() => expect(screen.getByText('Revision from reviewer comments')).toBeInTheDocument());
    const saved = (await mockApi.getPlan(PID))!;
    expect(saved.version).toBe(2);
    expect(saved.plan.projects.map(p => p.project_id)).toEqual(['raft-kv', 'course-planner', 'bike-rack-map']);
    // Highlights the comments did not mention are unchanged.
    const before = (await mockApi.getPlan(PID))!.plan.projects.flatMap(p => p.highlights).find(h => h.highlight_id === 'H2')!;
    expect(before.text).toBe('Wrote 42 pytest tests for the enrollment rules: seat limits, prerequisites and waitlist order.');
  });

  it('leaves the plan as it was when the student rejects', async () => {
    const user = renderAt('/review');
    await user.click(await screen.findByLabelText(/I would lead with the Raft project/));
    await user.click(screen.getByRole('button', { name: 'Propose a revision' }));
    await user.click(await screen.findByRole('button', { name: 'Reject' }));

    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Rejected. Version 1 is unchanged.'));
    expect((await mockApi.getPlan(PID))!.version).toBe(1);
  });

  it('never changes a locked highlight', async () => {
    await mockApi.lockHighlight(PID, 'H4', true);
    const user = renderAt('/review');
    await user.click(await screen.findByLabelText(/Lead with the timeout detail/));
    await user.click(screen.getByRole('button', { name: 'Propose a revision' }));

    const proposal = within(await screen.findByRole('region', { name: 'Proposed revision, not saved' }));
    expect(proposal.getByText(/Not changed: You locked H4/)).toBeInTheDocument();
    expect(proposal.getByRole('button', { name: /Accept/ })).toBeDisabled();
  });
});

describe('Review and revisions: reviewer', () => {
  it('shows the same review state as the student, comments on a highlight and sets a status', async () => {
    mockApi.setRole('reviewer');
    const user = renderAt('/review');
    expect(await screen.findByRole('heading', { level: 1, name: 'Review Riley’s plan' })).toBeInTheDocument();
    expect(inCard('H1').getByText('Not confirmed by Riley yet')).toBeInTheDocument();
    expect(inCard('H4').getByText(/Lead with the timeout detail/)).toBeInTheDocument();

    await user.click(inCard('H2').getByRole('button', { name: 'Comment on H2' }));
    await user.type(inCard('H2').getByLabelText('Your comment on H2'), 'Name the CI tool.');
    await user.click(inCard('H2').getByRole('button', { name: 'Add comment' }));
    await waitFor(() => expect(inCard('H2').getByText('Name the CI tool.')).toBeInTheDocument());

    await user.click(screen.getByRole('radio', { name: 'Ready' }));
    await user.click(screen.getByRole('button', { name: 'Save status' }));
    await waitFor(() => expect(screen.getByText(/You marked this plan/)).toHaveTextContent('Ready'));

    mockApi.setRole('student');
    const review = (await mockApi.getReview(PID))!;
    expect(review.status).toBe('ready');
    expect(review.comments.at(-1)).toMatchObject({ text: 'Name the CI tool.', target: { kind: 'highlight', highlight_id: 'H2' } });
  });

  it('shows nothing once the plan is assigned to someone else', async () => {
    await mockApi.requestReview(PID, 'sam');
    mockApi.setRole('reviewer');
    renderAt('/review');
    expect(await screen.findByRole('heading', { name: 'No plans assigned' })).toBeInTheDocument();
    await expect(mockApi.addComment('review-1', { kind: 'plan' }, 'hi')).rejects.toMatchObject({ status: 404 });
  });

  it('cannot use the student-only calls', async () => {
    mockApi.setRole('reviewer');
    await expect(mockApi.getPlan(PID)).rejects.toMatchObject({ status: 403 });
    await expect(mockApi.confirmHighlight(PID, 'H1')).rejects.toMatchObject({ status: 403 });
    await expect(mockApi.proposeRevision(PID, ['c1'])).rejects.toMatchObject({ status: 403 });
  });
});
