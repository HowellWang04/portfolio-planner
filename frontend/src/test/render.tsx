import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { App } from '../App';

/** Render the whole app at a path, as a signed-in user would see it. */
export function renderAt(path: string) {
  const user = userEvent.setup();
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  return user;
}

export const highlightCard = (id: string) => screen.getByRole('listitem', { name: `Highlight ${id}` });
export const inCard = (id: string) => within(highlightCard(id));
