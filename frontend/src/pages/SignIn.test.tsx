import { screen, waitFor, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { mockApi } from '../api/mock';
import { renderAt } from '../test/render';

// As in http mode: no demo controls, so the server's session decides who is signed in. The calls
// still go to the mock, which answers 401 without a session as the backend does.
vi.mock('../api/client', async importOriginal => ({
  ...(await importOriginal<typeof import('../api/client')>()),
  demo: null,
}));

type User = ReturnType<typeof renderAt>;

async function signIn(user: User, account: string, password = 'the demo password') {
  await user.type(screen.getByLabelText('Account'), account);
  await user.type(screen.getByLabelText('Password'), password);
  await user.click(screen.getByRole('button', { name: 'Sign in' }));
}

const projectRow = (name: string) =>
  within(screen.getByRole('navigation', { name: 'Your projects' })).getByRole('button', { name: new RegExp(`^${name}`) });

describe('Sign-in (http mode)', () => {
  it('asks a visitor with no session to sign in, then opens their first step', async () => {
    await mockApi.logout();
    const user = renderAt('/');
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in' })).toBeInTheDocument();
    // Focus moves in an effect after the render that shows the heading, so wait for it: on a busy
    // CI runner the check can otherwise run first.
    await waitFor(() => expect(screen.getByLabelText('Account')).toHaveFocus());
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeDisabled();

    await signIn(user, 'riley');
    expect(await screen.findByRole('heading', { level: 1, name: 'Project library' })).toBeInTheDocument();
    expect(screen.getByText(/^Signed in as/, { selector: '.rail-who p' })).toHaveTextContent('Signed in as Riley, demo student');
    expect(screen.queryByRole('group', { name: 'Preview the demo as' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Reset the demo data' })).not.toBeInTheDocument();
  });

  it('sends a reviewer to the review step', async () => {
    await mockApi.logout();
    const user = renderAt('/');
    await screen.findByRole('heading', { name: 'Sign in' });
    await signIn(user, 'morgan');
    expect(await screen.findByRole('heading', { level: 1, name: 'Review Riley’s plan' })).toBeInTheDocument();
  });

  it('shows the server’s sentence for a wrong account and keeps what was typed in Account', async () => {
    await mockApi.logout();
    const user = renderAt('/');
    await screen.findByRole('heading', { name: 'Sign in' });
    await signIn(user, 'nobody');

    expect(await screen.findByRole('alert')).toHaveTextContent('Wrong account or password.');
    expect(screen.getByLabelText('Account')).toHaveValue('nobody');
    expect(screen.getByLabelText('Password')).toHaveValue('');
    await waitFor(() => expect(screen.getByLabelText('Password')).toHaveFocus());
  });

  it('signs out on the server, and the next person starts at their own first step', async () => {
    const user = renderAt('/projects');
    await user.click(await screen.findByRole('button', { name: 'Sign out' }));

    expect(await screen.findByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    expect(screen.getByText('You are signed out.')).toBeInTheDocument();
    await expect(mockApi.getMe()).rejects.toMatchObject({ status: 401 });

    await signIn(user, 'morgan');
    expect(await screen.findByRole('heading', { level: 1, name: 'Review Riley’s plan' })).toBeInTheDocument();
  });

  it('returns to sign-in when the session ends mid-way, then back to the same page', async () => {
    const user = renderAt('/projects');
    await screen.findByRole('heading', { level: 1, name: 'Project library' });
    await waitFor(() => expect(projectRow('Raft Key-Value Store')).toBeInTheDocument());

    // The session cookie expires on the server while the page is open.
    await mockApi.logout();
    await user.click(projectRow('Raft Key-Value Store'));
    expect(await screen.findByText('Your session has ended. Sign in again to continue where you were.')).toBeInTheDocument();

    await signIn(user, 'riley');
    expect(await screen.findByRole('heading', { level: 2, name: 'Raft Key-Value Store' })).toBeInTheDocument();
  });
});
