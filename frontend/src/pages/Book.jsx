import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';
import { api } from '../api.js';
import { t, tp } from '../i18n.js';
import { Cover, FORMATS, ProgressBar } from '../components/BookCard.jsx';
import ChapterFinder from '../components/ChapterFinder.jsx';
import FixBook from '../components/FixBook.jsx';
import ReportProblem from '../components/ReportProblem.jsx';
import AddToCollection from '../components/AddToCollection.jsx';
import { useSendToKindle } from '../components/Kindle.jsx';
import { Spinner } from '../components/Searching.jsx';
import MoreMenu from '../components/MoreMenu.jsx';
import {
  ChaptersIcon, CheckIcon, CheckedIcon, CollectIcon, PictureIcon, EbookIcon, FixIcon, FlagIcon, MatchIcon, PlayIcon,
} from '../components/icons.jsx';
import { browsePath, currentChapter, detailParts, formatClock, formatDuration, plainText, progressLabel } from '../format.js';
import { usePlayer } from '../player/PlayerContext.jsx';
import { Shelf } from './Home.jsx';
import { Loading, Problem } from '../components/States.jsx';

// Longer than this, a description shows its first lines and a More button.
const LONG_DESCRIPTION = 400;

// One copy of the book, in words: "Ebook (EPUB) · eBooks · English".
export function versionLabel(v) {
  const kind = v.has_audio
    ? t('Audiobook, {length}', { length: formatDuration(v.duration) })
    : v.ebook_format
      ? t('Ebook ({format})', { format: v.ebook_format.toUpperCase() })
      : t('Book');
  return [kind, v.library, v.language].filter(Boolean).join(' · ');
}

// The copies of this book the library has. Picking one opens it and
// remembers it, so the Library's All tab opens that one next time.
function Versions({ id, versions, onPick }) {
  const navigate = useNavigate();
  const pick = (v) => {
    onPick(v.id);
    if (v.id !== id) navigate(`/book/${v.id}`);
  };
  return (
    <fieldset className="max-w-xl space-y-1">
      <legend className="text-sm text-zinc-400">
        {tp(versions.length, 'The library has this book {n} way. Pick the one to read or listen to:', 'The library has this book {n} ways. Pick the one to read or listen to:')}
      </legend>
      {versions.map((v) => {
        const Icon = (FORMATS[v.has_audio ? 'audiobook' : 'ebook'] || {}).Icon;
        return (
          <label key={v.id}
            className={`flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-sm ${v.id === id ? 'bg-zinc-800 text-zinc-50' : 'text-zinc-300 hover:bg-zinc-900'}`}>
            <input type="radio" name="version" className="check" checked={v.id === id} onChange={() => pick(v)} />
            {Icon && <Icon size={16} />}
            <span>{versionLabel(v)}</span>
            {v.chosen && <span className="text-xs text-sky-400">{t('Your pick')}</span>}
          </label>
        );
      })}
    </fieldset>
  );
}

function People({ label, children }) {
  return (
    <p className="text-sm text-zinc-300">
      <span className="text-zinc-500">{label} </span>
      {children}
    </p>
  );
}

export default function Book({ user }) {
  const { id } = useParams();
  const [book, setBook] = useState(null);
  const [error, setError] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [finding, setFinding] = useState(false);
  const [matching, setMatching] = useState(false);
  const [matchNote, setMatchNote] = useState(null);
  const [related, setRelated] = useState([]);
  const [more, setMore] = useState(false);
  const [versions, setVersions] = useState([]);
  const [reporting, setReporting] = useState(false);
  const [collecting, setCollecting] = useState(false);
  // Send to Kindle: an item for the "…" menu, and what it says.
  const kindle = useSendToKindle(book, user);
  // From the Problems page's Fix button: /book/:id?fix=1 opens Fix this book.
  const [params] = useSearchParams();
  const fixAsked = params.get('fix') === '1';
  const [fixing, setFixing] = useState(fixAsked);
  const [playerState, player] = usePlayer();
  const navigate = useNavigate();

  // Another book (or the Fix button's link) starts the page afresh.
  const [shown, setShown] = useState({ id, fixAsked });
  if (shown.id !== id || shown.fixAsked !== fixAsked) {
    setShown({ id, fixAsked });
    setBook(null);
    setLoadError(null);
    setFinding(false);
    setMatchNote(null);
    setMore(false);
    setRelated([]);
    setVersions([]);
    setReporting(false);
    setCollecting(false);
    setFixing(fixAsked);
  }

  useEffect(() => {
    api(`/items/${id}`)
      .then(setBook)
      .catch((e) => setLoadError(e));
    // Other books in its series and by its authors; the page works without them.
    api(`/items/${id}/related`)
      .then((rows) => setRelated(Array.isArray(rows) ? rows : []))
      .catch(() => setRelated([]));
    // Other copies of the book (an audiobook and an ebook, say); optional too.
    api(`/items/${id}/versions`)
      .then((r) => setVersions(Array.isArray(r && r.versions) ? r.versions : []))
      .catch(() => setVersions([]));
  }, [id, fixAsked]);

  // Remember which copy this person uses (only when there's a choice).
  const remember = (itemId) => {
    if (versions.length < 2) return;
    setVersions((vs) => vs.map((v) => ({ ...v, chosen: v.id === itemId })));
    api(`/items/${itemId}/version`, { method: 'PUT' }).catch(() => {});
  };

  // After new chapters are saved, show them.
  const reload = () => api(`/items/${id}`).then(setBook).catch(() => {});

  // Admins: find this book on Audible now, fill in what's empty and add
  // chapters (the same as automatic matching does for new books).
  const matchNow = async () => {
    setMatching(true);
    setMatchNote(null);
    setError(null);
    try {
      const r = await api(`/admin/matching/books/${id}`, { method: 'POST' });
      setMatchNote({ text: r.message, look: r.outcome === 'look' });
      reload();
    } catch (e) {
      setError(e.message);
    } finally {
      setMatching(false);
    }
  };

  const setFinished = async (finished) => {
    setBusy(true);
    try {
      const r = await api(`/items/${id}/finished`, { method: 'POST', body: { finished } });
      setBook((b) => ({ ...b, progress: r.progress }));
      setError(null);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  if (loadError && !book) return <Problem error={loadError} />;
  if (!book) return <Loading shape="title" />;

  const finished = book.progress && book.progress.finished;
  const admin = Boolean(user && user.is_admin);
  const here = playerState.session && playerState.session.item_id === book.id;
  const started = book.progress && book.progress.current_time > 0 && !finished;
  const listen = () => {
    remember(book.id);
    player.start(book.id);
    navigate('/player');
  };
  const label = progressLabel(book);
  const description = plainText(book.description);
  const long = description.length > LONG_DESCRIPTION;
  // Series and narrators are already named under the title.
  const details = detailParts(book, ['Series', 'Read by']);
  const now = currentChapter(book);
  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-5 sm:flex-row">
        <div className="w-48 shrink-0">
          <Cover src={book.cover} title={book.title} width={800} />
        </div>
        <div className="space-y-2">
          <h1 className="text-2xl font-semibold">{book.title}</h1>
          {book.subtitle && <p className="text-zinc-400">{book.subtitle}</p>}
          {book.authors.length > 0 && (
            <People label={t('by')}>
              {book.authors.map((a, i) => (
                <span key={a.id || a.name}>
                  {i > 0 && ', '}
                  {a.id ? <Link className="hover:text-sky-400" to={`/author/${a.id}`}>{a.name}</Link> : a.name}
                </span>
              ))}
            </People>
          )}
          {book.narrators.length > 0 && (
            <People label={t('Read by')}>
              {book.narrators.map((n, i) => (
                <span key={n}>
                  {i > 0 && ', '}
                  <Link className="hover:text-sky-400" to={browsePath('narrator', n)}>{n}</Link>
                </span>
              ))}
            </People>
          )}
          {book.series_list.length > 0 && (
            <People label={t('Series')}>
              {book.series_list.map((s, i) => (
                <span key={s.id}>
                  {i > 0 && ', '}
                  <Link className="hover:text-sky-400" to={`/series/${book.library_id}/${s.id}`}>
                    {s.name}{s.sequence ? ` #${s.sequence}` : ''}
                  </Link>
                </span>
              ))}
            </People>
          )}
          <p className="text-sm text-zinc-400">
            {[
              book.has_audio && t('Audiobook, {length}', { length: formatDuration(book.duration) }),
              book.ebook && t('Ebook ({format})', { format: (book.ebook.format || '').toUpperCase() }),
              book.published_year,
            ]
              .filter(Boolean)
              .join(' · ')}
          </p>
          {label && <p className="text-sm text-sky-400">{label}</p>}
          <div className="max-w-xs"><ProgressBar progress={book.progress} /></div>
          {versions.length > 1 && <Versions id={book.id} versions={versions} onPick={remember} />}
          {/* One row (DESIGN-RULES C5): the main action, up to three quiet
              buttons, then "…" for the rest. It wraps on a phone. */}
          <div data-testid="book-actions" className="flex flex-wrap gap-2 pt-2">
            {book.has_audio && (
              <button className="btn gap-2" onClick={listen}>
                <PlayIcon />{here ? t('Open the player') : started ? t('Resume') : t('Play')}
              </button>
            )}
            {book.ebook && book.ebook.readable && (
              <Link className={`${book.has_audio ? 'btn-quiet' : 'btn'} gap-2`} to={`/read/${book.id}`} onClick={() => remember(book.id)}>
                <EbookIcon size={20} />{book.progress && book.progress.ebook_location ? t('Keep reading') : t('Read')}
              </Link>
            )}
            <button className="btn-quiet gap-2" disabled={busy} onClick={() => setFinished(!finished)}>
              {finished ? <CheckedIcon /> : <CheckIcon />}{finished ? t('Mark not finished') : t('Mark finished')}
            </button>
            <button className="btn-quiet gap-2" aria-expanded={collecting} onClick={() => setCollecting(!collecting)}>
              <CollectIcon />{t('Add to a collection')}
            </button>
            <MoreMenu id="book-more" items={[
              { label: t('Choose my cover'), icon: <PictureIcon />, to: `/cover/abs/${book.id}` },
              kindle.item,
              { label: t('Report a problem'), icon: <FlagIcon />, onSelect: () => setReporting(true) },
              admin && { heading: t('Admin') },
              admin && { label: t('Fix this book'), icon: <FixIcon />, onSelect: () => setFixing(true) },
              admin && book.has_audio && {
                label: matching ? t('Matching…') : t('Match now'), icon: matching ? <Spinner /> : <MatchIcon />,
                onSelect: matchNow, disabled: matching,
              },
              admin && book.has_audio && { label: t('Find chapters'), icon: <ChaptersIcon />, onSelect: () => setFinding(true) },
            ]} />
          </div>
          {kindle.note}
          {matching && <p role="status" className="text-sm text-zinc-400">{t('Looking for this book on Audible…')}</p>}
          {matchNote && (
            <p role="status" className={`max-w-xl text-sm ${matchNote.look ? 'text-amber-400' : 'text-emerald-400'}`}>
              {matchNote.text}{' '}
              {matchNote.look && <Link className="underline hover:text-sky-400" to="/matching">{t('Open Matching')}</Link>}
            </p>
          )}
          {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
        </div>
      </div>
      {fixing && user && user.is_admin && <FixBook book={book} onSaved={reload} onClose={() => setFixing(false)} />}
      {collecting && <AddToCollection itemId={book.id} onClose={() => setCollecting(false)} />}
      {reporting && <ReportProblem itemId={book.id} onClose={() => setReporting(false)} />}
      {finding && (
        <div className="max-w-3xl">
          <ChapterFinder itemId={book.id} onSaved={reload} onClose={() => setFinding(false)} />
        </div>
      )}
      {description && (
        <section className="max-w-3xl space-y-1" aria-label={t('Description')}>
          <p className={`whitespace-pre-line text-sm leading-relaxed text-zinc-300 ${long && !more ? 'line-clamp-6' : ''}`}>
            {description}
          </p>
          {long && (
            <button type="button" className="text-sm text-sky-400 hover:underline" aria-expanded={more}
              onClick={() => setMore(!more)}>
              {more ? t('Less') : t('More')}
            </button>
          )}
          {book.description_source && <p className="text-xs text-zinc-500">{t('Description from {source}', { source: book.description_source })}</p>}
        </section>
      )}
      {details.length > 0 && (
        <section className="max-w-3xl space-y-2">
          <h2 className="font-medium">{t('Details')}</h2>
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-sm">
            {details.map(([name, parts]) => (
              <div key={name} className="contents">
                <dt className="text-zinc-500">{t(name)}</dt>
                <dd className="text-zinc-300">
                  {parts.map((p, i) => (
                    <span key={`${p.text}-${i}`}>
                      {i > 0 && ', '}
                      {p.field ? (
                        <Link className="underline decoration-zinc-600 underline-offset-2 hover:text-sky-400"
                          to={browsePath(p.field, p.value)}>{p.text}</Link>
                      ) : p.text}
                    </span>
                  ))}
                </dd>
              </div>
            ))}
          </dl>
        </section>
      )}
      {book.chapters.length > 0 && (
        <details className="card max-w-3xl">
          <summary className="cursor-pointer font-medium">
            {t('Chapters ({n})', { n: book.chapters.length })}
            {now >= 0 && <span className="font-normal text-zinc-400"> · {t('now in {chapter}', { chapter: book.chapters[now].title })}</span>}
          </summary>
          <ol className="mt-3 space-y-1 text-sm">
            {book.chapters.map((c, i) => (
              <li key={i} aria-current={i === now ? 'true' : undefined}
                className={`flex justify-between gap-4 border-b border-zinc-800 py-1 ${i === now ? 'text-sky-400' : ''}`}>
                <span>
                  {c.title}
                  {i === now && <span className="ml-2 text-xs">{t("You're here")}</span>}
                </span>
                <span className={i === now ? '' : 'text-zinc-500'}>{formatClock(c.start)}</span>
              </li>
            ))}
          </ol>
        </details>
      )}
      {related.map((row) => (
        <Shelf key={`${row.kind}-${row.id}`} shelf={row} />
      ))}
    </div>
  );
}
