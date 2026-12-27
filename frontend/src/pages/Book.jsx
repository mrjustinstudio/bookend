import { useEffect, useState } from 'react';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';
import { api } from '../api.js';
import { Cover, FORMATS, ProgressBar } from '../components/BookCard.jsx';
import ChapterFinder from '../components/ChapterFinder.jsx';
import FixBook from '../components/FixBook.jsx';
import ReportProblem from '../components/ReportProblem.jsx';
import AddToCollection from '../components/AddToCollection.jsx';
import { useSendToKindle } from '../components/Kindle.jsx';
import { Spinner } from '../components/Searching.jsx';
import {
  ChaptersIcon, CheckIcon, CheckedIcon, CollectIcon, PictureIcon, EbookIcon, FixIcon, FlagIcon, MatchIcon, PlayIcon,
} from '../components/icons.jsx';
import { browsePath, currentChapter, detailParts, formatClock, formatDuration, plainText, progressLabel } from '../format.js';
import { usePlayer } from '../player/PlayerContext.jsx';
import { Shelf } from './Home.jsx';

// Longer than this, a description shows its first lines and a More button.
const LONG_DESCRIPTION = 400;

// One copy of the book, in words: "Ebook (EPUB) · eBooks · English".
export function versionLabel(v) {
  const kind = v.has_audio
    ? `Audiobook, ${formatDuration(v.duration)}`
    : v.ebook_format
      ? `Ebook (${v.ebook_format.toUpperCase()})`
      : 'Book';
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
        The library has this book {versions.length} ways. Pick the one to read or listen to:
      </legend>
      {versions.map((v) => {
        const Icon = (FORMATS[v.has_audio ? 'audiobook' : 'ebook'] || {}).Icon;
        return (
          <label key={v.id}
            className={`flex cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-sm ${v.id === id ? 'bg-zinc-800 text-white' : 'text-zinc-300 hover:bg-zinc-900'}`}>
            <input type="radio" name="version" className="check" checked={v.id === id} onChange={() => pick(v)} />
            {Icon && <Icon size={16} />}
            <span>{versionLabel(v)}</span>
            {v.chosen && <span className="text-xs text-sky-400">Your pick</span>}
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
  const [busy, setBusy] = useState(false);
  const [finding, setFinding] = useState(false);
  const [matching, setMatching] = useState(false);
  const [matchNote, setMatchNote] = useState(null);
  const [related, setRelated] = useState([]);
  const [more, setMore] = useState(false);
  const [versions, setVersions] = useState([]);
  const [reporting, setReporting] = useState(false);
  const [collecting, setCollecting] = useState(false);
  // Send to Kindle: a button for the row below and what it says.
  const kindle = useSendToKindle(book, user);
  // From the Reports page's Fix button: /book/:id?fix=1 opens Fix this book.
  const [params] = useSearchParams();
  const fixAsked = params.get('fix') === '1';
  const [fixing, setFixing] = useState(fixAsked);
  const [playerState, player] = usePlayer();
  const navigate = useNavigate();

  useEffect(() => {
    setBook(null);
    setFinding(false);
    setMatchNote(null);
    setMore(false);
    setRelated([]);
    setVersions([]);
    setReporting(false);
    setCollecting(false);
    setFixing(fixAsked);
    api(`/items/${id}`)
      .then(setBook)
      .catch((e) => setError(e.message));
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

  if (error && !book) return <p role="alert" className="text-sm text-red-400">{error}</p>;
  if (!book) return <p className="text-sm text-zinc-400">Loading…</p>;

  const finished = book.progress && book.progress.finished;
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
          <h2 className="text-2xl font-semibold">{book.title}</h2>
          {book.subtitle && <p className="text-zinc-400">{book.subtitle}</p>}
          {book.authors.length > 0 && (
            <People label="by">
              {book.authors.map((a, i) => (
                <span key={a.id || a.name}>
                  {i > 0 && ', '}
                  {a.id ? <Link className="hover:text-sky-400" to={`/author/${a.id}`}>{a.name}</Link> : a.name}
                </span>
              ))}
            </People>
          )}
          {book.narrators.length > 0 && (
            <People label="Read by">
              {book.narrators.map((n, i) => (
                <span key={n}>
                  {i > 0 && ', '}
                  <Link className="hover:text-sky-400" to={browsePath('narrator', n)}>{n}</Link>
                </span>
              ))}
            </People>
          )}
          {book.series_list.length > 0 && (
            <People label="Series">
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
              book.has_audio && `Audiobook, ${formatDuration(book.duration)}`,
              book.ebook && `Ebook (${(book.ebook.format || '').toUpperCase()})`,
              book.published_year,
            ]
              .filter(Boolean)
              .join(' · ')}
          </p>
          {label && <p className="text-sm text-sky-400">{label}</p>}
          <div className="max-w-xs"><ProgressBar progress={book.progress} /></div>
          {versions.length > 1 && <Versions id={book.id} versions={versions} onPick={remember} />}
          {/* Buttons in rows of equal widths, edge to edge, each with an icon. */}
          <div data-testid="book-actions" className="action-row pt-2">
            {book.has_audio && (
              <button className="btn gap-2" onClick={listen}>
                <PlayIcon />{here ? 'Open the player' : started ? 'Resume' : 'Play'}
              </button>
            )}
            {book.ebook && book.ebook.readable && (
              <Link className={`${book.has_audio ? 'btn-quiet' : 'btn'} gap-2`} to={`/read/${book.id}`} onClick={() => remember(book.id)}>
                <EbookIcon size={20} />{book.progress && book.progress.ebook_location ? 'Keep reading' : 'Read'}
              </Link>
            )}
            <button className="btn-quiet gap-2" disabled={busy} onClick={() => setFinished(!finished)}>
              {finished ? <CheckedIcon /> : <CheckIcon />}{finished ? 'Mark not finished' : 'Mark finished'}
            </button>
          </div>
          <div data-testid="more-actions" className="action-row">
            <button className="btn-quiet gap-2" aria-expanded={collecting} onClick={() => setCollecting(!collecting)}>
              <CollectIcon />Add to a collection
            </button>
            <Link className="btn-quiet gap-2" to={`/cover/abs/${book.id}`}>
              <PictureIcon />Choose my cover
            </Link>
            {user && user.is_admin && (
              <button className="btn-quiet gap-2" aria-expanded={fixing} onClick={() => setFixing(!fixing)}>
                <FixIcon />Fix this book
              </button>
            )}
            {kindle.button}
            <button className="btn-quiet gap-2" aria-expanded={reporting} onClick={() => setReporting(!reporting)}>
              <FlagIcon />Report a problem
            </button>
            {user && user.is_admin && book.has_audio && (
              <button className="btn-quiet gap-2" disabled={matching} onClick={matchNow}>
                {matching ? <><Spinner />Matching…</> : <><MatchIcon />Match now</>}
              </button>
            )}
            {user && user.is_admin && book.has_audio && (
              <button className="btn-quiet gap-2" aria-expanded={finding} onClick={() => setFinding(!finding)}>
                <ChaptersIcon />Find chapters
              </button>
            )}
          </div>
          {kindle.note}
          {matching && <p role="status" className="text-sm text-zinc-400">Looking for this book on Audible…</p>}
          {matchNote && (
            <p role="status" className={`max-w-xl text-sm ${matchNote.look ? 'text-amber-400' : 'text-emerald-400'}`}>
              {matchNote.text}{' '}
              {matchNote.look && <Link className="underline hover:text-sky-400" to="/matching">Open Matching</Link>}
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
        <section className="max-w-3xl space-y-1" aria-label="Description">
          <p className={`whitespace-pre-line text-sm leading-relaxed text-zinc-300 ${long && !more ? 'line-clamp-6' : ''}`}>
            {description}
          </p>
          {long && (
            <button type="button" className="text-sm text-sky-400 hover:underline" aria-expanded={more}
              onClick={() => setMore(!more)}>
              {more ? 'Less' : 'More'}
            </button>
          )}
          {book.description_source && <p className="text-xs text-zinc-500">Description from {book.description_source}</p>}
        </section>
      )}
      {details.length > 0 && (
        <section className="max-w-3xl space-y-2">
          <h3 className="font-medium">Details</h3>
          <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-sm">
            {details.map(([name, parts]) => (
              <div key={name} className="contents">
                <dt className="text-zinc-500">{name}</dt>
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
            Chapters ({book.chapters.length})
            {now >= 0 && <span className="font-normal text-zinc-400"> · now in {book.chapters[now].title}</span>}
          </summary>
          <ol className="mt-3 space-y-1 text-sm">
            {book.chapters.map((c, i) => (
              <li key={i} aria-current={i === now ? 'true' : undefined}
                className={`flex justify-between gap-4 border-b border-zinc-800 py-1 ${i === now ? 'text-sky-400' : ''}`}>
                <span>
                  {c.title}
                  {i === now && <span className="ml-2 text-xs">You're here</span>}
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
