import { useEffect, useMemo, useState } from 'react';
import { Link, useParams } from 'react-router';
import { api } from '../api.js';
import { Cover, ProgressBar } from '../components/BookCard.jsx';
import { Placeholders } from '../components/Searching.jsx';
import { formatDay, formatDuration } from '../format.js';
import { usePlayer } from '../player/PlayerContext.jsx';
import { Loading, Problem, useToast } from '../components/States.jsx';
import { t, tp } from '../i18n.js';

// Podcasts, from Audiobookshelf's podcast libraries: episodes you're partway
// through, the newest episodes, and every show. Episodes play in Bookend's
// own player and keep their place on every device. An episode is new while
// you haven't started it and it came out in the last two weeks.

// "3 new" (the same words for one in English).
const newCount = (n) => tp(n, '{n} new', '{n} new');

export function ExplicitMark({ on }) {
  if (!on) return null;
  return (
    <>
      <span title={t('Explicit')} aria-hidden="true"
        className="ml-1 inline-flex h-4 min-w-4 items-center justify-center rounded-sm bg-zinc-700 px-1 align-middle text-[10px] font-semibold text-zinc-100">
        E
      </span>
      <span className="sr-only"> {t('Explicit')}</span>
    </>
  );
}

export function NewMark({ children = t('New') }) {
  return (
    <span className="ml-2 inline-flex items-center rounded-full bg-sky-500/15 px-2 py-0.5 align-middle text-xs font-medium text-sky-300">
      {children}
    </span>
  );
}

// "Dec 2, 2026 · 45 min", "· 12 min left" or "· Played".
export function episodeLine(e) {
  const parts = [formatDay(e.published_at)];
  const p = e.progress;
  if (p && p.finished) parts.push(t('Played'));
  else if (p && p.current_time > 0 && e.duration) parts.push(t('{time} left', { time: formatDuration(e.duration - p.current_time) }));
  else if (e.duration) parts.push(formatDuration(e.duration));
  return parts.filter(Boolean).join(' · ');
}

function ShowCard({ show }) {
  // Named by the words it shows: title, author, then how many are new (the badge on the
  // picture, read out last).
  return (
    <Link to={`/podcasts/show/${show.id}`} className="group block space-y-1">
      <div className="relative">
        <Cover src={show.cover} title={show.title} width={400} />
        {show.new > 0 && (
          <span className="absolute right-1.5 top-1.5 rounded-full bg-sky-700 px-2 py-0.5 text-xs font-semibold text-white shadow" aria-hidden="true">
            {newCount(show.new)}
          </span>
        )}
      </div>
      <p className="line-clamp-2 text-sm font-medium group-hover:text-sky-400">
        {show.title}<ExplicitMark on={show.explicit} />
      </p>
      {show.author && <p className="line-clamp-1 text-xs text-zinc-400">{show.author}</p>}
      {show.new > 0 && <span className="sr-only">{newCount(show.new)}</span>}
    </Link>
  );
}

// One episode: play it, see your place, mark it played or not.
export function EpisodeRow({ episode, showName = false, onChanged, selected, onSelect }) {
  const [state, player] = usePlayer();
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const playing = state.session && state.session.episode_id === episode.id && state.session.item_id === episode.show_id;
  const finished = Boolean(episode.progress && episode.progress.finished);
  const started = Boolean(episode.progress && episode.progress.current_time > 0 && !finished);

  const mark = async () => {
    setBusy(true);
    try {
      await api(`/podcasts/shows/${episode.show_id}/finished`, {
        method: 'POST', body: { episode_ids: [episode.id], finished: !finished },
      });
      if (onChanged) onChanged();
    } catch (e) {
      toast(e.message, { error: true });
    } finally {
      setBusy(false);
    }
  };

  const pausing = playing && state.playing;
  const word = pausing ? t('Pause') : started ? t('Carry on') : t('Play');
  const title = episode.title;
  const wordFor = pausing ? t('Pause {title}', { title }) : started ? t('Carry on {title}', { title }) : t('Play {title}', { title });
  const play = () => {
    if (playing) player.toggle();
    else player.startEpisode(episode.show_id, episode.id);
  };

  return (
    <li className="flex gap-3 px-3 py-3">
      {onSelect && (
        <input type="checkbox" className="mt-1.5 h-4 w-4 shrink-0" checked={selected} onChange={() => onSelect(episode.id)}
          aria-label={t('Choose {title}', { title: episode.title })} />
      )}
      {showName && (
        <Link to={`/podcasts/show/${episode.show_id}`} className="w-14 shrink-0" aria-label={episode.show}>
          <Cover src={episode.cover} title="" width={120} />
        </Link>
      )}
      <div className="min-w-0 flex-1 space-y-1">
        {showName && <p className="truncate text-xs text-zinc-400">{episode.show}</p>}
        <p className={`font-medium ${playing ? 'text-sky-400' : ''}`}>
          {episode.title}
          {episode.new && <NewMark />}
        </p>
        <p className="text-xs text-zinc-400">{episodeLine(episode)}</p>
        {episode.summary && <p className="line-clamp-2 text-sm text-zinc-400">{episode.summary}</p>}
        {started && <div className="max-w-xs"><ProgressBar progress={episode.progress} /></div>}
        <div className="flex flex-wrap gap-2 pt-1">
          <button type="button" className="btn" onClick={play} aria-label={wordFor}>
            {word}
          </button>
          <button type="button" className="btn-quiet" onClick={mark} disabled={busy}>
            {finished ? t('Mark not played') : t('Mark played')}
          </button>
        </div>
      </div>
    </li>
  );
}

function EpisodeList({ episodes, showName, onChanged, selected, onSelect }) {
  return (
    <ul className="divide-y divide-zinc-800 rounded-md border border-zinc-800">
      {episodes.map((e) => (
        <EpisodeRow key={`${e.show_id}-${e.id}`} episode={e} showName={showName} onChanged={onChanged}
          selected={selected ? selected.includes(e.id) : false} onSelect={onSelect} />
      ))}
    </ul>
  );
}

function useLoad(path, tick) {
  const [got, setGot] = useState({ key: null, data: null, error: null });
  const key = `${path}#${tick}`;
  useEffect(() => {
    let live = true;
    api(path)
      .then((data) => live && setGot({ key, data, error: null }))
      .catch((e) => live && setGot({ key, data: null, error: e }));
    return () => {
      live = false;
    };
  }, [path, key]);
  // Keep showing the last answer while a fresh one is on its way.
  return [got.data, got.error, got.key === key];
}

export default function Podcasts() {
  const [tick, setTick] = useState(0);
  const [data, error] = useLoad('/podcasts', tick);
  const [words, setWords] = useState('');
  const shows = useMemo(() => {
    if (!data) return [];
    const w = words.trim().toLowerCase();
    if (!w) return data.shows;
    return data.shows.filter((s) => `${s.title} ${s.author || ''}`.toLowerCase().includes(w));
  }, [data, words]);
  const changed = () => setTick((n) => n + 1);

  if (error) return <Problem error={error} />;
  if (!data) return <Placeholders shape="books" />;
  if (!data.libraries.length) {
    return <p className="text-sm text-zinc-400">{t('Audiobookshelf has no podcast library for you yet.')}</p>;
  }
  return (
    <div className="space-y-8">
      <h1 className="text-2xl font-semibold">{t('Podcasts')}</h1>
      {data.continue.length > 0 && (
        <section className="space-y-3" aria-labelledby="pod-continue">
          <h2 id="pod-continue" className="text-lg font-medium">{t('Continue listening')}</h2>
          <EpisodeList episodes={data.continue} showName onChanged={changed} />
        </section>
      )}
      {data.latest.length > 0 && (
        <section className="space-y-3" aria-labelledby="pod-latest">
          <h2 id="pod-latest" className="text-lg font-medium">{t('Latest episodes')}</h2>
          <EpisodeList episodes={data.latest.slice(0, 10)} showName onChanged={changed} />
        </section>
      )}
      <section className="space-y-3" aria-labelledby="pod-shows">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="pod-shows" className="text-lg font-medium">{t('Shows')}</h2>
          <input type="search" className="field w-full sm:w-64" placeholder={t('Find a podcast')} aria-label={t('Find a podcast')}
            value={words} onChange={(e) => setWords(e.target.value)} />
        </div>
        {data.shows.length === 0 && <p className="text-sm text-zinc-400">{t('No podcasts here yet.')}</p>}
        {data.shows.length > 0 && shows.length === 0 && <p className="text-sm text-zinc-400">{t('No podcast has those words.')}</p>}
        <div className="cover-grid">
          {shows.map((s) => <ShowCard key={s.id} show={s} />)}
        </div>
      </section>
    </div>
  );
}

export function PodcastShow() {
  const { id } = useParams();
  const [sort, setSort] = useState('newest');
  const [tick, setTick] = useState(0);
  const [show, error, fresh] = useLoad(`/podcasts/shows/${id}?sort=${sort}`, tick);
  const [selected, setSelected] = useState([]);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const [more, setMore] = useState(false);
  const changed = () => setTick((n) => n + 1);

  if (error) return <Problem error={error} />;
  if (!show || (!fresh && show.id !== id)) return <Loading shape="title" />;

  const pick = (episodeId) =>
    setSelected((now) => (now.includes(episodeId) ? now.filter((x) => x !== episodeId) : [...now, episodeId]));
  const mark = async (ids, finished) => {
    setBusy(true);
    try {
      // At most 500 a time.
      for (let i = 0; i < ids.length; i += 500) {
        await api(`/podcasts/shows/${show.id}/finished`, {
          method: 'POST', body: { episode_ids: ids.slice(i, i + 500), finished },
        });
      }
      setSelected([]);
      changed();
    } catch (e) {
      toast(e.message, { error: true });
    } finally {
      setBusy(false);
    }
  };
  const unplayed = show.episode_list.filter((e) => !(e.progress && e.progress.finished)).map((e) => e.id);
  const description = show.description || '';
  const long = description.length > 400;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row">
        <div className="w-48 shrink-0"><Cover src={show.cover} title={show.title} width={600} /></div>
        <div className="min-w-0 space-y-2">
          <h1 className="text-2xl font-semibold" data-title={show.title}>{show.title}<ExplicitMark on={show.explicit} /></h1>
          {show.author && <p className="text-zinc-300">{show.author}</p>}
          <p className="text-sm text-zinc-400">
            {[tp(show.episodes, '{n} episode', '{n} episodes'), show.new ? newCount(show.new) : null, ...show.genres]
              .filter(Boolean).join(' · ')}
          </p>
          {description && (
            <div className="space-y-1">
              <p className={`whitespace-pre-line text-sm text-zinc-300 ${long && !more ? 'line-clamp-4' : ''}`}>{description}</p>
              {long && (
                <button type="button" className="text-sm text-sky-400 hover:underline" onClick={() => setMore(!more)}>
                  {more ? t('Show less') : t('Show more')}
                </button>
              )}
            </div>
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <select className="field w-auto" aria-label={t('Order')} value={sort} onChange={(e) => setSort(e.target.value)}>
          <option value="newest">{t('Newest first')}</option>
          <option value="oldest">{t('Oldest first')}</option>
        </select>
        {selected.length > 0 ? (
          <>
            <button type="button" className="btn" disabled={busy} onClick={() => mark(selected, true)}>
              {tp(selected.length, 'Mark {n} played', 'Mark {n} played')}
            </button>
            <button type="button" className="btn-quiet" disabled={busy} onClick={() => mark(selected, false)}>
              {tp(selected.length, 'Mark {n} not played', 'Mark {n} not played')}
            </button>
            <button type="button" className="btn-quiet" onClick={() => setSelected([])}>{t('Clear')}</button>
          </>
        ) : (
          unplayed.length > 0 && (
            <button type="button" className="btn-quiet" disabled={busy} onClick={() => mark(unplayed, true)}>
              {t('Mark all played')}
            </button>
          )
        )}
      </div>
      {show.episode_list.length === 0
        ? <p className="text-sm text-zinc-400">{t('No episodes here yet.')}</p>
        : <EpisodeList episodes={show.episode_list} onChanged={changed} selected={selected} onSelect={pick} />}
    </div>
  );
}
