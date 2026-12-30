import { useCallback, useEffect, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api.js';
import { N, t } from '../i18n.js';
import { Cover } from '../components/BookCard.jsx';
import { CoverSearch } from '../components/FixBook.jsx';
import { withBase } from '../base.js';
import { Loading, Problem } from '../components/States.jsx';
import ConfirmDialog from '../components/Confirm.jsx';

// What a cover is chosen for, by its kind in the address: a book, a comic,
// a shared collection or one of the person's own.
// `joins` and `none` are its words on the page (translated where shown).
const BOOK_WORDS = {
  joins: N('Pictures you upload join this book’s gallery so others can use them too. Your name isn’t shown.'),
  none: N('No one has put up a picture for this book yet.'),
};
const COMIC_WORDS = {
  joins: N('Pictures you upload join this comic’s gallery so others can use them too. Your name isn’t shown.'),
  none: N('No one has put up a picture for this comic yet.'),
};
const COLLECTION_WORDS = {
  joins: N('Pictures you upload join this collection’s gallery so others can use them too. Your name isn’t shown.'),
  none: N('No one has put up a picture for this collection yet.'),
};
export const KINDS = {
  abs: { what: 'book', ...BOOK_WORDS, path: (id) => `/items/${id}`, back: (id) => `/book/${id}` },
  kavita: { what: 'comic', ...COMIC_WORDS, path: (id) => `/comics/series/${id}`, back: (id) => `/comics/series/${id}` },
  shared: { what: 'collection', ...COLLECTION_WORDS, path: (id) => `/collections/shared/${id}`, back: (id) => `/collections/shared/${id}` },
  mine: { what: 'collection', ...COLLECTION_WORDS, path: (id) => `/collections/mine/${id}`, back: (id) => `/collections/mine/${id}` },
};

// Choose my cover: a picture from the gallery everyone shares, an upload,
// or (for a book) one the cover search finds. Only the person sees it,
// except an admin choosing a shared collection's picture for everyone.
export default function ChooseCover() {
  const { kind, id } = useParams();
  const about = KINDS[kind] || KINDS.abs;
  const target = `${kind}:${id}`;
  const [thing, setThing] = useState(null);
  const [gallery, setGallery] = useState(null);
  const [everyone, setEveryone] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(
    () =>
      Promise.all([api(about.path(id)), api(`/pictures?${new URLSearchParams({ target })}`)]).then(
        ([found, g]) => {
          setThing(found);
          setGallery(g);
        },
      ),
    [about, id, target],
  );

  useEffect(() => {
    load().catch((e) => setError(e.message));
  }, [load]);

  async function run(work, done) {
    setBusy(true);
    setError(null);
    setNote(null);
    try {
      await work();
      await load();
      setNote(done);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  const forAll = everyone && gallery && gallery.can_choose_for_everyone;
  const choose = (pictureId) =>
    run(
      () => api('/pictures/choice', { method: 'PUT', body: { target, picture_id: pictureId, everyone: forAll } }),
      pictureId ? t('Cover changed.') : t('Back to the usual cover.'),
    );
  const upload = (file) =>
    run(async () => {
      const q = new URLSearchParams({ target, choose: String(!forAll) });
      const pic = await api(`/pictures?${q}`, { method: 'POST', file });
      if (forAll) await api('/pictures/choice', { method: 'PUT', body: { target, picture_id: pic.id, everyone: true } });
    }, t('Picture added and chosen.'));
  const useFound = (f) =>
    run(() => api(`/pictures/found?${new URLSearchParams({ target })}`, { method: 'POST', body: { found: f.token } }),
      t('Cover changed.'));
  const [dropping, setDropping] = useState(null);
  const remove = (p) => setDropping(p);
  const takeDown = () =>
    run(() => api(`/pictures/${dropping.id}`, { method: 'DELETE' }), t('Picture taken down.')).finally(() => setDropping(null));

  const collection = about.what === 'collection';
  const title = collection ? t('Choose a picture') : t('Choose my cover');
  // Until the picture and the gallery are here, the page's heading is hidden.
  if (error && !thing) return <><h1 className="sr-only">{title}</h1><Problem error={error} /></>;
  if (!thing || !gallery) return <><h1 className="sr-only">{title}</h1><Loading shape="pictures" /></>;
  const name = thing.title || thing.name || '';
  const now = forAll ? gallery.everyone : gallery.chosen;
  const shown = collection ? thing.picture : thing.cover;
  return (
    <div className="max-w-4xl space-y-5">
      <p className="text-sm"><Link className="text-zinc-400 hover:text-sky-400" to={about.back(id)}>{name}</Link></p>
      <div className="flex flex-col gap-4 sm:flex-row">
        <div className="w-40 shrink-0"><Cover src={shown} title={name} width={400} /></div>
        <div className="space-y-2">
          <h1 className="text-xl font-semibold">{title}</h1>
          <p className="text-sm text-zinc-400">
            {forAll
              ? t('Everyone sees the picture you choose here, unless they chose their own.')
              : collection ? t('Only you see the picture you choose.') : t('Only you see the cover you choose.')}{' '}
            {t(about.joins)}
          </p>
          {gallery.can_choose_for_everyone && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={everyone} onChange={(e) => setEveryone(e.target.checked)} />
              {t('Choose for everyone (admins)')}
            </label>
          )}
          <div className="flex flex-wrap gap-2">
            <label className={`btn cursor-pointer ${busy ? 'pointer-events-none opacity-50' : ''}`}>
              {t('Upload a picture')}
              <input type="file" className="sr-only" accept="image/jpeg,image/png,image/webp,image/gif" disabled={busy}
                onChange={(e) => {
                  const file = e.target.files && e.target.files[0];
                  e.target.value = '';
                  if (file) upload(file);
                }} />
            </label>
            {now && <button type="button" className="btn-quiet" disabled={busy} onClick={() => choose(null)}>{collection ? t('Use the usual picture') : t('Use the usual cover')}</button>}
          </div>
          <p className="text-xs text-zinc-500">{t('JPEG, PNG, WebP or GIF, up to 10 MB.')}</p>
          {note && <p role="status" className="text-sm text-emerald-400">{note}</p>}
          {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
        </div>
      </div>
      <section className="space-y-2">
        <h2 className="font-medium">{t('Gallery')}</h2>
        {gallery.pictures.length === 0 ? (
          <p className="text-sm text-zinc-400">{t(about.none)}</p>
        ) : (
          <ul className="grid grid-cols-[repeat(auto-fill,minmax(8rem,1fr))] gap-3" aria-label={t('Gallery')}>
            {gallery.pictures.map((p, n) => (
              <li key={p.id} className="space-y-1">
                <button type="button" className="group block w-full" disabled={busy || p.id === now}
                  onClick={() => choose(p.id)} aria-label={p.id === now ? t('Picture {n}, in use', { n: n + 1 }) : t('Use picture {n}', { n: n + 1 })}>
                  <img src={withBase(`${p.picture}?width=300`)} alt="" loading="lazy"
                    className={`aspect-square w-full rounded-md bg-zinc-800 object-contain ${p.id === now ? 'ring-2 ring-sky-500' : 'group-hover:ring-2 group-hover:ring-sky-500'}`} />
                </button>
                <p className="flex items-center justify-between gap-1 text-xs text-zinc-500">
                  <span>{p.id === now ? t('In use') : p.yours ? t('Your picture') : ''}</span>
                  {p.can_remove && (
                    <button type="button" className="hover:text-red-400" disabled={busy} onClick={() => remove(p)}
                      aria-label={t('Take down picture {n}', { n: n + 1 })}>{t('Take down')}</button>
                  )}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>
      {kind === 'abs' && (
        <section className="space-y-2">
          <h2 className="font-medium">{t('Find a cover')}</h2>
          <CoverSearch itemId={id} title={thing.title} author={thing.author} busy={busy} onPick={useFound} />
        </section>
      )}
      {dropping && (
        <ConfirmDialog title={t('Take this picture down?')} action={t('Take down')} busy={busy} onConfirm={takeDown}
          onCancel={() => setDropping(null)}>
          {t("It's taken down for everyone, not just for you.")}
        </ConfirmDialog>
      )}
    </div>
  );
}
