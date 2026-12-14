import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { describe, expect, it } from 'vitest';
import { mockApi } from '../api/mock';
import { App } from '../App';

function renderAt(path: string) {
  const user = userEvent.setup();
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  return user;
}

const projectList = () => screen.getByRole('navigation', { name: 'Your projects' });
const row = (name: string) => within(projectList()).getByRole('button', { name: new RegExp(name) });

describe('Project library', () => {
  it('lists the demo projects and opens the first one', async () => {
    renderAt('/projects');
    expect(await screen.findByRole('heading', { level: 1, name: 'Project library' })).toBeInTheDocument();
    await waitFor(() => expect(within(projectList()).getAllByRole('button', { name: /project,/ })).toHaveLength(5));
    expect(await screen.findByRole('heading', { level: 2, name: 'Course Planner API' })).toBeInTheDocument();
    expect(screen.getByText('5 projects in your library.')).toBeInTheDocument();
    expect(row('Course Planner API')).toHaveAttribute('aria-current', 'true');
  });

  it('shows why a file is not used and keeps facts labeled code-observed', async () => {
    renderAt('/projects?project=course-planner');
    expect(await screen.findByText('Not used: Looks like a secrets file')).toBeInTheDocument();
    const facts = screen.getByRole('heading', { name: 'Facts read by code' }).closest('section')!;
    expect(within(facts).getAllByText('Code-observed')).toHaveLength(4);
    expect(within(facts).getByText(/not available for uploaded files/)).toBeInTheDocument();
  });

  it('marking a part as Mine updates the project list', async () => {
    const user = renderAt('/projects?project=dorm-energy');
    await screen.findByRole('heading', { level: 2, name: 'Dorm Energy Dashboard' });
    expect(within(row('Dorm Energy Dashboard')).getByText('Your part is not marked yet')).toBeInTheDocument();

    for (const part of ['Data cleaning script', 'PostgreSQL schema and queries', 'Dashboard charts']) {
      const group = screen.getByRole('radiogroup', { name: `Who did: ${part}` });
      await user.click(within(group).getByRole('radio', { name: part === 'Dashboard charts' ? 'Shared' : 'Mine' }));
      await waitFor(() => expect(within(group).getByRole('radio', { name: /Mine|Shared/, checked: true })).toBeInTheDocument());
    }

    await waitFor(() =>
      expect(within(row('Dorm Energy Dashboard')).getByText('Your part is marked')).toBeInTheDocument(),
    );
    const saved = await mockApi.getProject('dorm-energy');
    expect(saved.contributions.map(c => c.mark)).toEqual(['mine', 'mine', 'shared']);
  });

  it('saves the statement of a project with no README', async () => {
    const user = renderAt('/projects?project=study-group-bot');
    const results = await screen.findByLabelText('Results, if any');
    await user.type(results, 'Used by 40 students in one class server.');
    await user.click(screen.getByRole('button', { name: 'Save statement' }));

    // The toast region is always present, so wait for its text rather than for the element.
    await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Statement saved'));
    const saved = await mockApi.getProject('study-group-bot');
    expect(saved.statement?.results).toBe('Used by 40 students in one class server.');
    expect(saved.statement?.purpose).toBe('A Discord bot that schedules study sessions for a class server.');
  });

  it('does not carry a half-written statement over to another project', async () => {
    const user = renderAt('/projects?project=study-group-bot');
    await user.type(await screen.findByLabelText('Results, if any'), 'draft text');
    await user.click(screen.getByRole('button', { name: /New project/ }));
    await user.type(screen.getByLabelText('Project name'), 'Second Bot');
    await user.click(screen.getByRole('button', { name: 'Add project' }));

    await screen.findByRole('heading', { level: 2, name: 'Second Bot' });
    expect(screen.getByLabelText('Results, if any')).toHaveValue('');
  });

  it('adds a team project and asks for its team size', async () => {
    const user = renderAt('/projects');
    await user.click(await screen.findByRole('button', { name: 'New project' }));
    await user.type(screen.getByLabelText('Project name'), 'Ride Share');
    await user.click(screen.getByRole('checkbox', { name: 'Team project' }));
    const size = screen.getByLabelText('People on the team, you included');
    await user.clear(size);
    await user.type(size, '4');
    await user.click(screen.getByRole('button', { name: 'Add project' }));

    expect(await screen.findByRole('heading', { level: 2, name: 'Ride Share' })).toBeInTheDocument();
    expect(row('Ride Share')).toHaveTextContent('Course project, team of 4');
    expect(screen.getByText('6 projects in your library.')).toBeInTheDocument();
  });

  it('lets the student list the parts of a new team project and mark one as theirs', async () => {
    const user = renderAt('/projects');
    await user.click(await screen.findByRole('button', { name: 'New project' }));
    await user.type(screen.getByLabelText('Project name'), 'Ride Share');
    await user.click(screen.getByRole('checkbox', { name: 'Team project' }));
    await user.click(screen.getByRole('button', { name: 'Add project' }));
    await screen.findByRole('heading', { level: 2, name: 'Ride Share' });
    expect(screen.getByText(/No parts listed yet/)).toBeInTheDocument();

    const form = screen.getByRole('form', { name: 'Add a part' });
    const add = within(form).getByRole('button', { name: 'Add part' });
    expect(add).toBeDisabled();
    await user.type(within(form).getByLabelText('A part of the project, in a few words'), '  Matching   API ');
    await user.click(add);

    const group = await screen.findByRole('radiogroup', { name: 'Who did: Matching API' });
    expect(within(group).getByRole('radio', { name: 'Mine' })).not.toBeChecked();
    expect(within(form).getByLabelText('A part of the project, in a few words')).toHaveValue('');
    await waitFor(() => expect(within(row('Ride Share')).getByText('Your part is not marked yet')).toBeInTheDocument());

    await user.click(within(group).getByRole('radio', { name: 'Mine' }));
    await waitFor(() => expect(within(row('Ride Share')).getByText('Your part is marked')).toBeInTheDocument());
    const [project] = (await mockApi.listProjects()).filter(p => p.name === 'Ride Share');
    expect((await mockApi.getProject(project.project_id)).contributions).toEqual([
      expect.objectContaining({ text: 'Matching API', mark: 'mine' }),
    ]);
  });

  it('refuses parts on a solo project, as the backend does', async () => {
    await expect(mockApi.addContribution('bike-rack-map', 'Anything')).rejects.toMatchObject({ status: 409 });
  });

  it('uploads a file, shows it indexing, then as evidence', async () => {
    const user = renderAt('/projects?project=raft-kv');
    await screen.findByRole('heading', { level: 2, name: 'Raft Key-Value Store' });
    const input = document.getElementById('upload-input') as HTMLInputElement;
    await user.upload(input, new File(['# Notes\nWe measured failover.'], 'notes.md', { type: 'text/markdown' }));

    const item = (await screen.findByText('notes.md')).closest('li')!;
    await waitFor(() => expect(item).toHaveTextContent('Used as evidence'), { timeout: 3000 });
  });

  it('explains why a file cannot be uploaded and does not send it', async () => {
    const user = userEvent.setup({ applyAccept: false });
    render(
      <MemoryRouter initialEntries={['/projects?project=raft-kv']}>
        <App />
      </MemoryRouter>,
    );
    await screen.findByRole('heading', { level: 2, name: 'Raft Key-Value Store' });
    const input = document.getElementById('upload-input') as HTMLInputElement;
    await user.upload(input, new File(['{}'], 'analysis.ipynb'));

    expect(await screen.findByRole('alert')).toHaveTextContent('analysis.ipynb cannot be read');
    const saved = await mockApi.getProject('raft-kv');
    expect(saved.documents.map(d => d.path)).not.toContain('analysis.ipynb');
  });

  it('shows an error with a retry when a project does not exist', async () => {
    renderAt('/projects?project=nope');
    expect(await screen.findByText('This project does not exist or is not yours.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
  });
});

describe('Reviewer preview', () => {
  it('keeps the project library closed to a reviewer', async () => {
    const user = renderAt('/projects');
    await screen.findByRole('heading', { level: 1, name: 'Project library' });
    await user.click(screen.getByRole('button', { name: 'Reviewer' }));

    expect(await screen.findByRole('heading', { name: 'Only the student can open this' })).toBeInTheDocument();
    expect(screen.queryByRole('navigation', { name: 'Your projects' })).not.toBeInTheDocument();
    await expect(mockApi.listProjects()).rejects.toMatchObject({ status: 403 });
  });

  it('sends a reviewer from the home page to the review step', async () => {
    mockApi.setRole('reviewer');
    renderAt('/');
    expect(await screen.findByRole('heading', { level: 1, name: 'Review Riley’s plan' })).toBeInTheDocument();
  });
});
