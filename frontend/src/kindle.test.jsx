import { describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { KindleCard, MailCard, useSendToKindle } from './components/Kindle.jsx';

const PROVIDERS = [
  { id: 'gmail', name: 'Gmail', host: 'smtp.gmail.com', port: 587, security: 'starttls', username: 'address',
    password: 'App password', help: 'Turn on 2-Step Verification, then make an app password.', link: 'https://example.com/gmail' },
  { id: 'outlook', name: 'Outlook.com or Hotmail', works: false, help: 'Outlook.com wants Microsoft’s own sign-in.', link: null },
  { id: 'other', name: 'Other mail server', host: null, port: null, security: null, username: null,
    password: 'Password', help: 'Type the server, port and security.', link: null },
];
const OFF = {
  smtp_provider: null, smtp_host: null, smtp_port: 587, smtp_security: 'starttls', smtp_username: null,
  smtp_from: null, smtp_from_name: null, smtp_password_set: false, ready: false, providers: PROVIDERS,
};
const ON = {
  ...OFF, smtp_provider: 'gmail', smtp_host: 'smtp.gmail.com', smtp_username: 'books@example.com',
  smtp_from: 'books@example.com', smtp_password_set: true, ready: true,
};
const KINDLE = {
  address: null, ready: true, sender: 'books@example.com', allowed: true, formats: ['epub', 'pdf'], max_mb: 50,
  amazon_settings: 'https://www.amazon.com/mycd',
};

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

function mockFetch(routes) {
  const fn = vi.fn((url, init = {}) => {
    const handler = routes[`${init.method || 'GET'} ${url}`];
    if (!handler) return reply(404, { detail: 'Not here.' });
    return typeof handler === 'function' ? handler(init) : reply(200, handler);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

const sent = (fn, call) => JSON.parse(fn.mock.calls.find(([url, init]) => `${init && init.method} ${url}` === call)[1].body);

describe('the mail account on Connections', () => {
  it('sets up Gmail with an app password and never shows it again', async () => {
    const fetchMock = mockFetch({ 'GET /api/admin/mail': OFF, 'PUT /api/admin/mail': ON });
    render(<MailCard />);
    const user = userEvent.setup();
    expect(await screen.findByText('Not set up')).toBeInTheDocument();
    await user.selectOptions(screen.getByLabelText('Mail provider'), 'gmail');
    expect(screen.getByText(/make an app password/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Gmail\'s help page' })).toHaveAttribute('href', 'https://example.com/gmail');
    await user.type(screen.getByLabelText('Send from this address'), 'books@example.com');
    await user.type(screen.getByLabelText('Mail password or key'), 'abcd efgh');
    await user.click(screen.getByRole('button', { name: 'Save email' }));
    expect(await screen.findByText('On')).toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('Saved. Send a test email to check it.');
    expect(sent(fetchMock, 'PUT /api/admin/mail')).toMatchObject({
      smtp_provider: 'gmail', smtp_from: 'books@example.com', smtp_password: 'abcd efgh', smtp_port: null,
    });
    expect(screen.queryByText('abcd efgh')).not.toBeInTheDocument();
    expect(screen.getByText('Saved (hidden)')).toBeInTheDocument();
  });

  it('says why Outlook can’t be used, and won’t save it', async () => {
    mockFetch({ 'GET /api/admin/mail': OFF });
    render(<MailCard />);
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText('Mail provider'), 'outlook');
    expect(screen.getByText(/Microsoft’s own sign-in/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save email' })).toBeDisabled();
    expect(screen.queryByLabelText('Mail password or key')).not.toBeInTheDocument();
  });

  it('sends a test email and shows the server’s answer when it fails', async () => {
    const fetchMock = mockFetch({
      'GET /api/admin/mail': ON,
      'POST /api/admin/mail/test': (init) =>
        JSON.parse(init.body).to === 'bad@example.com'
          ? reply(502, { detail: 'The mail server turned down the user name or password.' })
          : reply(200, { sent: true }),
    });
    render(<MailCard />);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText('Test email address'), 'me@example.com');
    await user.click(screen.getByRole('button', { name: 'Send test email' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Test email sent.');
    expect(sent(fetchMock, 'POST /api/admin/mail/test')).toEqual({ to: 'me@example.com' });
    await user.clear(screen.getByLabelText('Test email address'));
    await user.type(screen.getByLabelText('Test email address'), 'bad@example.com');
    await user.click(screen.getByRole('button', { name: 'Send test email' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('turned down the user name or password');
  });
});

describe('the Kindle address on My account', () => {
  it('saves the address and shows who to approve on Amazon', async () => {
    const fetchMock = mockFetch({
      'GET /api/me/kindle': KINDLE,
      'PUT /api/me/kindle': (init) =>
        JSON.parse(init.body).address === 'me@gmail.com'
          ? reply(422, { detail: 'Use your Send-to-Kindle address, the one that ends in @kindle.com.' })
          : reply(200, { ...KINDLE, address: 'reader@kindle.com' }),
    });
    render(<MemoryRouter><KindleCard user={{ is_admin: false }} /></MemoryRouter>);
    const user = userEvent.setup();
    const steps = await screen.findByRole('list', { name: 'How to set up Send to Kindle' });
    expect(within(steps).getByText('books@example.com')).toBeInTheDocument();
    expect(within(steps).getByRole('link', { name: 'Manage Your Content and Devices' })).toHaveAttribute('href', 'https://www.amazon.com/mycd');
    const box = screen.getByLabelText('Your Send-to-Kindle address');
    await user.type(box, 'me@gmail.com');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('ends in @kindle.com');
    await user.clear(box);
    await user.type(box, 'reader@kindle.com');
    await user.click(screen.getByRole('button', { name: 'Save' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Saved.');
    expect(sent(fetchMock, 'PUT /api/me/kindle')).toEqual({ address: 'me@gmail.com' });
    expect(screen.getByRole('button', { name: 'Remove' })).toBeInTheDocument();
  });

  it('tells admins where to set it up when the server has no mail account', async () => {
    mockFetch({ 'GET /api/me/kindle': { ...KINDLE, ready: false, sender: null } });
    render(<MemoryRouter><KindleCard user={{ is_admin: true }} /></MemoryRouter>);
    expect(await screen.findByText(/isn’t set up on this server yet/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Admin, Connections' })).toHaveAttribute('href', '/connections');
  });
});

function KindleButton({ book, user }) {
  const kindle = useSendToKindle(book, user);
  // The book page puts this item in its "…" menu; a plain button stands in here.
  const item = kindle.item;
  return (
    <div>
      {item && <button type="button" disabled={item.disabled} onClick={item.onSelect}>{item.label}</button>}
      {kindle.note}
    </div>
  );
}

const EPUB = { id: 'b1', ebook: { format: 'epub', size: 512000, readable: true } };
const READER = { can_download: true };

describe('Send to Kindle on a book', () => {
  it('sends the book and says where it went', async () => {
    const fetchMock = mockFetch({
      'GET /api/me/kindle': { ...KINDLE, address: 'reader@kindle.com' },
      'POST /api/items/b1/send-to-kindle': { sent: true, to: 'reader@kindle.com' },
    });
    render(<MemoryRouter><KindleButton book={EPUB} user={READER} /></MemoryRouter>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Send to Kindle' }));
    expect(await screen.findByRole('status')).toHaveTextContent('Sent to reader@kindle.com.');
    expect(screen.getByRole('status')).toHaveTextContent('books@example.com');
    expect(fetchMock.mock.calls.some(([url, init]) => url === '/api/items/b1/send-to-kindle' && init.method === 'POST')).toBe(true);
  });

  it('says it is sending while it sends, since the book page’s menu has closed', async () => {
    let answer;
    mockFetch({
      'GET /api/me/kindle': { ...KINDLE, address: 'reader@kindle.com' },
      'POST /api/items/b1/send-to-kindle': () => new Promise((ok) => { answer = ok; }),
    });
    render(<MemoryRouter><KindleButton book={EPUB} user={READER} /></MemoryRouter>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Send to Kindle' }));
    expect(screen.getByRole('status')).toHaveTextContent('Sending to your Kindle…');
    expect(screen.getByRole('button', { name: 'Sending…' })).toBeDisabled();
    answer(reply(200, { sent: true, to: 'reader@kindle.com' }));
    expect(await screen.findByText(/Sent to reader@kindle\.com\./)).toBeInTheDocument();
  });

  it('asks for the Kindle address first, without sending', async () => {
    const fetchMock = mockFetch({ 'GET /api/me/kindle': KINDLE });
    render(<MemoryRouter><KindleButton book={EPUB} user={READER} /></MemoryRouter>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Send to Kindle' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Add your Kindle address on My account first.');
    expect(screen.getByRole('link', { name: 'Open My account' })).toHaveAttribute('href', '/account#kindle');
    expect(fetchMock.mock.calls.some(([url]) => url.includes('send-to-kindle'))).toBe(false);
  });

  it('links to My account when the server says the address is missing, in any language', async () => {
    const problem = (status, detail, code) => Promise.resolve({
      ok: false, status, json: () => Promise.resolve({ detail }),
      headers: { get: (name) => (name === 'X-Bookend-Problem' ? code : null) },
    });
    mockFetch({
      'GET /api/me/kindle': { ...KINDLE, address: 'reader@kindle.com' },
      'POST /api/items/b1/send-to-kindle': () => problem(409, 'Füge zuerst deine Kindle-Adresse unter Mein Konto hinzu.', 'kindle-address'),
    });
    render(<MemoryRouter><KindleButton book={EPUB} user={READER} /></MemoryRouter>);
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Send to Kindle' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Füge zuerst deine Kindle-Adresse');
    expect(screen.getByRole('link', { name: 'Open My account' })).toHaveAttribute('href', '/account#kindle');
  });

  it('shows no My account link when mail isn’t set up on the server', async () => {
    mockFetch({
      'GET /api/me/kindle': { ...KINDLE, address: 'reader@kindle.com' },
      'POST /api/items/b1/send-to-kindle': () => reply(409, { detail: 'Send to Kindle isn’t set up on this server yet. Ask whoever runs Bookend. (My account)' }),
    });
    render(<MemoryRouter><KindleButton book={EPUB} user={READER} /></MemoryRouter>);
    await userEvent.setup().click(await screen.findByRole('button', { name: 'Send to Kindle' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('isn’t set up on this server');
    expect(screen.queryByRole('link', { name: 'Open My account' })).not.toBeInTheDocument();
  });

  it('explains files Kindle can’t take', async () => {
    mockFetch({ 'GET /api/me/kindle': { ...KINDLE, address: 'reader@kindle.com' } });
    const mobi = { id: 'b2', ebook: { format: 'mobi', size: 1000, readable: true } };
    render(<MemoryRouter><KindleButton book={mobi} user={READER} /></MemoryRouter>);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Send to Kindle' }));
    expect(screen.getByRole('alert')).toHaveTextContent('doesn’t take MOBI files, only EPUB and PDF');
  });

  it('shows nothing without permission, an ebook or a mail account', async () => {
    const fetchMock = mockFetch({ 'GET /api/me/kindle': { ...KINDLE, ready: false } });
    const { rerender } = render(<MemoryRouter><KindleButton book={EPUB} user={{ can_download: false }} /></MemoryRouter>);
    expect(fetchMock).not.toHaveBeenCalled();
    rerender(<MemoryRouter><KindleButton book={{ id: 'b3', ebook: null }} user={READER} /></MemoryRouter>);
    expect(fetchMock).not.toHaveBeenCalled();
    rerender(<MemoryRouter><KindleButton book={EPUB} user={READER} /></MemoryRouter>);
    await vi.waitFor(() => expect(fetchMock).toHaveBeenCalled());
    expect(screen.queryByRole('button', { name: 'Send to Kindle' })).not.toBeInTheDocument();
  });
});
