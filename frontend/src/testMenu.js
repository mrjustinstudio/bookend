// For tests: open a page's "…" menu (MoreMenu) and pick an item, or read
// what it offers.
import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';

export async function pickMore(name, user = userEvent) {
  await user.click(await screen.findByRole('button', { name: 'More actions' }));
  await user.click(screen.getByRole('menuitem', { name }));
}

export async function moreItems(user = userEvent) {
  await user.click(await screen.findByRole('button', { name: 'More actions' }));
  return screen.getAllByRole('menuitem').map((m) => m.textContent);
}
