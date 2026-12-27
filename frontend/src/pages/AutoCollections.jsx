import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router';
import { api } from '../api.js';
import SearchArea, { NothingFound, SearchButton, useSearching } from '../components/Searching.jsx';

export const KINDS = [
  { value: 'series', label: 'A series' },
  { value: 'author', label: 'An author' },
  { value: 'genre', label: 'Genres' },
  { value: 'tag', label: 'Tags' },
  { value: 'list', label: 'A Bindarr list' },
  { value: 'smart', label: 'Conditions' },
];

// Conditions: what each one looks at, and the ways it can compare.
export const FIELDS = {
  title: { label: 'Title', ops: [['contains', 'has the words'], ['is', 'is']] },
  author: { label: 'Author', ops: [['is', 'is'], ['contains', 'has the words'], ['not', 'isn’t']] },
  narrator: { label: 'Narrator', ops: [['is', 'is'], ['contains', 'has the words'], ['not', 'isn’t']] },
  genre: { label: 'Genre', ops: [['is', 'is'], ['not', 'isn’t']] },
  tag: { label: 'Tag', ops: [['is', 'is'], ['not', 'isn’t']] },
  publisher: { label: 'Publisher', ops: [['is', 'is'], ['contains', 'has the words']] },
  language: { label: 'Language', ops: [['is', 'is'], ['not', 'isn’t']] },
  year: { label: 'Year published', ops: [['under', 'before'], ['over', 'after'], ['is', 'in']] },
  hours: { label: 'Length in hours', ops: [['under', 'shorter than'], ['over', 'longer than']] },
  added_days: { label: 'Added in the last (days)', ops: [['within', 'days']] },
  format: { label: 'Has', ops: [['is', 'kind']] },
};

const blank = () => ({
  id: null,
  name: '',
  description: '',
  kind: 'series',
  value: '',
  values: '',
  match: 'any',
  list_id: '',
  conditions: [{ field: 'year', op: 'under', value: '' }],
  smartMatch: 'all',
  sort: 'title',
  desc: false,
  limit: '',
});

const words = (text) => text.split(',').map((x) => x.trim()).filter(Boolean);

export function ruleFrom(form) {
  if (form.kind === 'series' || form.kind === 'author') return { value: form.value.trim() };
  if (form.kind === 'genre' || form.kind === 'tag') return { values: words(form.values), match: form.match };
  if (form.kind === 'list') return { list_id: Number(form.list_id) };
  const rule = {
    conditions: form.conditions.map((c) => ({ field: c.field, op: c.op, value: String(c.value).trim() })),
    match: form.smartMatch,
    sort: form.sort,
    desc: form.desc,
  };
  if (Number(form.limit) > 0) rule.limit = Number(form.limit);
  return rule;
}

function formFrom(r) {
  const f = { ...blank(), id: r.id, name: r.name, description: r.description || '', kind: r.kind };
  const rule = r.rule || {};
  if (r.kind === 'series' || r.kind === 'author') f.value = rule.value || '';
  if (r.kind === 'genre' || r.kind === 'tag') {
    f.values = (rule.values || []).join(', ');
    f.match = rule.match || 'any';
  }
  if (r.kind === 'list') f.list_id = String(rule.list_id || '');
  if (r.kind === 'smart') {
    f.conditions = rule.conditions && rule.conditions.length ? rule.conditions : f.conditions;
    f.smartMatch = rule.match || 'all';
    f.sort = rule.sort || 'title';
    f.desc = Boolean(rule.desc);
    f.limit = rule.limit ? String(rule.limit) : '';
  }
  return f;
}

export function describe(r, lists) {
  const rule = r.rule || {};
  if (r.kind === 'series') return `Every book in the series ${rule.value}, in order`;
  if (r.kind === 'author') return `Every book by ${rule.value}`;
  if (r.kind === 'genre' || r.kind === 'tag') {
    const joiner = rule.match === 'all' ? ' and ' : ' or ';
    return `Books with the ${r.kind === 'genre' ? 'genre' : 'tag'} ${(rule.values || []).join(joiner)}`;
  }
  if (r.kind === 'list') {
    const list = (lists || []).find((l) => l.id === rule.list_id);
    return `The books from Bindarr’s list ${list ? list.name : `#${rule.list_id}`} that the library has`;
  }
  return `Books that meet ${rule.match === 'any' ? 'any' : 'all'} of ${(rule.conditions || []).length} condition(s)`;
}

function when(seconds) {
  return seconds ? new Date(seconds * 1000).toLocaleString() : 'not yet';
}

function Condition({ c, onChange, onRemove, n }) {
  const field = FIELDS[c.field] || FIELDS.title;
  return (
    <div className="flex flex-wrap items-end gap-2" role="group" aria-label={`Condition ${n + 1}`}>
      <select className="field w-auto" aria-label="Looks at" value={c.field}
        onChange={(e) => onChange({ field: e.target.value, op: FIELDS[e.target.value].ops[0][0], value: e.target.value === 'format' ? 'audiobook' : '' })}>
        {Object.entries(FIELDS).map(([k, f]) => <option key={k} value={k}>{f.label}</option>)}
      </select>
      {field.ops.length > 1 && (
        <select className="field w-auto" aria-label="How" value={c.op} onChange={(e) => onChange({ ...c, op: e.target.value })}>
          {field.ops.map(([v, label]) => <option key={v} value={v}>{label}</option>)}
        </select>
      )}
      {c.field === 'format' ? (
        <select className="field w-auto" aria-label="Kind" value={c.value} onChange={(e) => onChange({ ...c, value: e.target.value })}>
          <option value="audiobook">an audiobook</option>
          <option value="ebook">an ebook</option>
        </select>
      ) : (
        <input className="field w-40" aria-label="Value" value={c.value}
          inputMode={['year', 'hours', 'added_days'].includes(c.field) ? 'decimal' : undefined}
          onChange={(e) => onChange({ ...c, value: e.target.value })} />
      )}
      <button type="button" className="btn-quiet px-2" onClick={onRemove} aria-label={`Remove condition ${n + 1}`}>Remove</button>
    </div>
  );
}

function RuleForm({ start, lists, listsProblem, onSaved, onCancel }) {
  const [form, setForm] = useState(start);
  const [preview, setPreview] = useState(null);
  const search = useSearching();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const set = (change) => {
    setForm({ ...form, ...change });
    // What was found, or is being looked for, belongs to the old choices.
    setPreview(null);
    search.stop();
  };
  const body = () => ({ name: form.name.trim(), description: form.description, kind: form.kind, rule: ruleFrom(form) });

  const look = () => {
    const asked = { ...body(), name: form.name.trim() || 'Preview' };
    setPreview(null);
    setError(null);
    // What it's called in the messages; a list of conditions has no short name.
    const list = (lists || []).find((l) => String(l.id) === String(form.list_id));
    const words = { series: form.value, author: form.value, genre: form.values, tag: form.values, list: list && list.name }[form.kind];
    search.run({ words: (words || '').trim(), key: JSON.stringify(asked) }, () => api('/admin/collection-rules/preview', { method: 'POST', body: asked }), setPreview, setError);
  };
  const save = async (e) => {
    e.preventDefault();
    if (!form.name.trim()) {
      setError('Give it a name.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const r = form.id
        ? await api(`/admin/collection-rules/${form.id}`, { method: 'PATCH', body: { name: body().name, description: form.description, rule: body().rule } })
        : await api('/admin/collection-rules', { method: 'POST', body: body() });
      onSaved(r);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="card space-y-4" onSubmit={save} noValidate aria-label={form.id ? 'Change automatic collection' : 'New automatic collection'}>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="space-y-1 text-sm">
          <span className="block text-zinc-400">Name</span>
          <input className="field" maxLength={100} value={form.name} onChange={(e) => set({ name: e.target.value })} />
        </label>
        <label className="space-y-1 text-sm">
          <span className="block text-zinc-400">Books from</span>
          <select className="field" value={form.kind} disabled={Boolean(form.id)} onChange={(e) => set({ kind: e.target.value })}>
            {KINDS.map((k) => <option key={k.value} value={k.value}>{k.label}</option>)}
          </select>
        </label>
        <label className="space-y-1 text-sm sm:col-span-2">
          <span className="block text-zinc-400">About it (optional)</span>
          <input className="field" maxLength={2000} value={form.description} onChange={(e) => set({ description: e.target.value })} />
        </label>
      </div>
      {(form.kind === 'series' || form.kind === 'author') && (
        <label className="block space-y-1 text-sm">
          <span className="block text-zinc-400">{form.kind === 'series' ? 'Series name' : 'Author’s name'}</span>
          <input className="field" value={form.value} onChange={(e) => set({ value: e.target.value })} />
        </label>
      )}
      {(form.kind === 'genre' || form.kind === 'tag') && (
        <div className="flex flex-wrap items-end gap-2">
          <label className="flex-1 space-y-1 text-sm">
            <span className="block text-zinc-400">{form.kind === 'genre' ? 'Genres' : 'Tags'} (commas between)</span>
            <input className="field" value={form.values} onChange={(e) => set({ values: e.target.value })} />
          </label>
          <select className="field w-auto" aria-label="Which books" value={form.match} onChange={(e) => set({ match: e.target.value })}>
            <option value="any">Books with any of them</option>
            <option value="all">Books with all of them</option>
          </select>
        </div>
      )}
      {form.kind === 'list' && (
        lists === null ? (
          <p className="text-sm text-zinc-400">
            Connect Bindarr first: add its key on the <Link className="text-sky-400" to="/settings/connections">Connections</Link> page in Settings.
          </p>
        ) : (
          <label className="block space-y-1 text-sm">
            <span className="block text-zinc-400">Bindarr list</span>
            <select className="field" value={form.list_id} onChange={(e) => set({ list_id: e.target.value })}>
              <option value="">Pick one</option>
              {lists.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
            </select>
            {listsProblem && <span className="block text-red-400">{listsProblem}</span>}
          </label>
        )
      )}
      {form.kind === 'smart' && (
        <div className="space-y-3">
          <select className="field w-auto" aria-label="Which books" value={form.smartMatch} onChange={(e) => set({ smartMatch: e.target.value })}>
            <option value="all">Books that meet all of these</option>
            <option value="any">Books that meet any of these</option>
          </select>
          {form.conditions.map((c, n) => (
            <Condition key={n} n={n} c={c}
              onChange={(nc) => set({ conditions: form.conditions.map((x, i) => (i === n ? nc : x)) })}
              onRemove={() => set({ conditions: form.conditions.filter((_, i) => i !== n) })} />
          ))}
          <button type="button" className="btn-quiet" onClick={() => set({ conditions: [...form.conditions, { field: 'title', op: 'contains', value: '' }] })}>
            Add a condition
          </button>
          <div className="flex flex-wrap items-end gap-2">
            <label className="space-y-1 text-sm">
              <span className="block text-zinc-400">In order of</span>
              <select className="field w-auto" value={form.sort} onChange={(e) => set({ sort: e.target.value })}>
                <option value="title">Title</option>
                <option value="author">Author</option>
                <option value="published">Year published</option>
                <option value="added">Date added</option>
                <option value="length">Length</option>
              </select>
            </label>
            <label className="flex min-h-11 items-center gap-2 text-sm">
              <input type="checkbox" className="check" checked={form.desc} onChange={(e) => set({ desc: e.target.checked })} />
              Backwards (newest, longest or Z first)
            </label>
            <label className="space-y-1 text-sm">
              <span className="block text-zinc-400">At most (optional)</span>
              <input className="field w-24" inputMode="numeric" value={form.limit} onChange={(e) => set({ limit: e.target.value })} />
            </label>
          </div>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <SearchButton type="button" searching={search.searching} className="btn-quiet" disabled={busy} onClick={look}>See which books</SearchButton>
        <button className="btn" disabled={busy}>{busy ? 'Working…' : form.id ? 'Save' : 'Make it'}</button>
        <button type="button" className="btn-quiet" onClick={onCancel}>Cancel</button>
      </div>
      <SearchArea search={search} shape="lines" count={3} />
      {preview && (
        <div role="status" className="space-y-1 text-sm">
          {preview.count === 0 && search.words ? <NothingFound words={search.words} /> : <p>{preview.count} {preview.count === 1 ? 'book' : 'books'}{preview.count > preview.titles.length ? `, the first ${preview.titles.length}:` : preview.count ? ':' : '.'}</p>}
          {preview.titles.length > 0 && <p className="text-zinc-400">{preview.titles.join(' · ')}</p>}
        </div>
      )}
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
    </form>
  );
}

// Admins: automatic collections. Each is a rule; Bookend keeps an
// Audiobookshelf collection up to date with it when books are added, and
// every day.
export default function AutoCollections() {
  const [data, setData] = useState(null);
  const [editing, setEditing] = useState(null);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState(null);
  const [error, setError] = useState(null);
  const [dropping, setDropping] = useState(null);
  const [keep, setKeep] = useState(false);

  const load = useCallback(
    () =>
      api('/admin/collection-rules')
        .then(setData)
        .catch((e) => setError(e.message)),
    [],
  );
  useEffect(() => {
    load();
  }, [load]);

  const run = async (work, done) => {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      const r = await work();
      setNote(typeof done === 'function' ? done(r) : done);
      await load();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };
  const ranWords = (r) => (r.problems ? `Updated, but ${r.problems} had a problem (see below).` : 'Updated.');

  return (
    <div className="mx-auto w-full max-w-3xl space-y-4">
      <p className="text-sm"><Link className="text-zinc-400 hover:text-sky-400" to="/collections">Collections</Link></p>
      <h2 className="text-xl font-semibold">Automatic collections</h2>
      <p className="text-sm text-zinc-400">
        Shared collections that fill themselves: from a series, an author, genres, tags, a Bindarr list or conditions.
        Bookend updates them in Audiobookshelf when books are added, and every day. Making one with the name of an
        existing shared collection takes that one over.
      </p>
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
      {note && <p role="status" className="text-sm text-emerald-400">{note}</p>}
      {!data && !error && <p className="text-sm text-zinc-400">Loading…</p>}
      {data && !editing && (
        <div className="flex flex-wrap gap-2">
          <button className="btn" onClick={() => setEditing(blank())}>New automatic collection</button>
          {data.rules.length > 0 && (
            <button className="btn-quiet" disabled={busy}
              onClick={() => run(() => api('/admin/collection-rules/run', { method: 'POST' }), ranWords)}>
              Update them all now
            </button>
          )}
        </div>
      )}
      {editing && data && (
        <RuleForm start={editing} lists={data.lists} listsProblem={data.lists_problem}
          onCancel={() => setEditing(null)}
          onSaved={(r) => {
            setEditing(null);
            setNote(r.ran && r.ran.problem ? `Saved. ${r.ran.problem}` : `Saved: ${r.last_count} ${r.last_count === 1 ? 'book' : 'books'}.`);
            load();
          }} />
      )}
      {data && data.rules.length === 0 && !editing && <p className="text-sm text-zinc-400">None yet.</p>}
      {data && data.rules.length > 0 && (
        <ul className="space-y-2">
          {data.rules.map((r) => (
            <li key={r.id} className="card space-y-1">
              <p className="font-medium">{r.name}</p>
              <p className="text-sm text-zinc-300">{describe(r, data.lists)}</p>
              <p className="text-xs text-zinc-500">
                {r.last_count} {r.last_count === 1 ? 'book' : 'books'} · last updated {when(r.last_run)}
              </p>
              {r.last_error && <p className="text-sm text-red-400">{r.last_error}</p>}
              {dropping === r.id ? (
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <label className="flex min-h-11 items-center gap-2 text-sm">
                    <input type="checkbox" className="check" checked={keep} onChange={(e) => setKeep(e.target.checked)} />
                    Keep its collection as an ordinary shared one
                  </label>
                  <button className="btn" disabled={busy}
                    onClick={() => run(() => api(`/admin/collection-rules/${r.id}?keep=${keep}`, { method: 'DELETE' }), 'Deleted.').then(() => setDropping(null))}>
                    Yes, delete
                  </button>
                  <button className="btn-quiet" onClick={() => setDropping(null)}>No</button>
                </div>
              ) : (
                <div className="flex flex-wrap gap-2 pt-1">
                  <button className="btn-quiet" disabled={busy}
                    onClick={() => run(() => api(`/admin/collection-rules/${r.id}/run`, { method: 'POST' }), ranWords)}>
                    Update now
                  </button>
                  <button className="btn-quiet" onClick={() => setEditing(formFrom(r))}>Change</button>
                  <button className="btn-quiet" onClick={() => { setKeep(false); setDropping(r.id); }}>Delete</button>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
