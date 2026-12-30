import { Suspense, useCallback, useEffect, useState } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router';
import { api } from './api.js';
import { N, labels, pickLanguage, setLanguage, t, useLanguage } from './i18n.js';
import Login from './pages/Login.jsx';
import Home from './pages/Home.jsx';
// Home shows comic series with the Comics page's own cards, so that page is
// part of the main script anyway.
import Comics from './pages/Comics.jsx';
import PlayerBar from './player/PlayerBar.jsx';
import PageLoadProblem from './components/PageLoadProblem.jsx';
import { PROBLEMS_CHANGED, UPDATES_CHANGED } from './events.js';
import { lazyPage, lazyPart } from './lazyPage.js';
import Layout from './components/Layout.jsx';
import AccountMenu from './components/AccountMenu.jsx';
import Shortcuts from './components/Shortcuts.jsx';
import UpdateBanner from './components/UpdateBanner.jsx';
import SetupReminder from './components/SetupReminder.jsx';
import { ConnectionBanner, NoSuchPage, NotAllowed, NotSetUp, RetryScope, ToastProvider } from './components/States.jsx';
import { Spinner } from './components/Searching.jsx';
import { inApp } from './inApp.js';
import {
  ChaptersIcon,
  CollectIcon,
  ComicsIcon,
  MusicIcon,
  PodcastIcon,
  HomeIcon,
  LibraryIcon,
  LogsIcon,
  SystemIcon,
  UsersIcon,
  PlugIcon,
  BackupsIcon,
  MatchIcon,
  RatingsIcon,
  ProblemsIcon,
  SearchIcon,
  SettingsIcon,
} from './components/icons.jsx';
// The website's version is its package's (frontend/package.json), the same
// number as the server's: the release workflow refuses a tag where they differ.
import { version } from '../package.json';
import { PlayerProvider, usePlayer } from './player/PlayerContext.jsx';

// Pages load when first opened, so the first visit downloads less (Lighthouse on a
// phone). Sign-in and Home come with the main script.
const Account = lazyPage(() => import('./pages/Account.jsx'));
const LinkTv = lazyPage(() => import('./pages/LinkTv.jsx'));
const MoveOver = lazyPage(() => import('./pages/MoveOver.jsx'));
const Logs = lazyPage(() => import('./pages/Logs.jsx'));
const Updates = lazyPage(() => import('./pages/Updates.jsx'));
const Connections = lazyPage(() => import('./pages/Connections.jsx'));
const Backups = lazyPage(() => import('./pages/Backups.jsx'));
const Users = lazyPage(() => import('./pages/Users.jsx'));
const Chapters = lazyPage(() => import('./pages/Chapters.jsx'));
const Matching = lazyPage(() => import('./pages/Matching.jsx'));
const Ratings = lazyPage(() => import('./pages/Ratings.jsx'));
const Problems = lazyPage(() => import('./pages/Problems.jsx'));
const ReportPage = lazyPage(() => import('./pages/ReportPage.jsx'));
const Collections = lazyPage(() => import('./pages/Collections.jsx'));
const Collection = lazyPage(() => import('./pages/Collection.jsx'));
const AutoCollections = lazyPage(() => import('./pages/AutoCollections.jsx'));
const CollectPage = lazyPage(() => import('./pages/CollectPage.jsx'));
const Browse = lazyPage(() => import('./pages/Browse.jsx'));
const ChooseCover = lazyPage(() => import('./pages/ChooseCover.jsx'));
const CoverSet = lazyPage(() => import('./pages/CoverSet.jsx'));
const Reader = lazyPage(() => import('./pages/Reader.jsx'));
const Library = lazyPage(() => import('./pages/Library.jsx'));
const Search = lazyPage(() => import('./pages/Search.jsx'));
const Book = lazyPage(() => import('./pages/Book.jsx'));
const Series = lazyPage(() => import('./pages/Series.jsx'));
const Settings = lazyPage(() => import('./pages/Settings.jsx'));
const AppearanceSettings = lazyPart(() => import('./pages/Settings.jsx'), 'AppearanceSettings');
const PlayerSettings = lazyPart(() => import('./pages/Settings.jsx'), 'PlayerSettings');
const ReadingSettings = lazyPart(() => import('./pages/Settings.jsx'), 'ReadingSettings');
const Status = lazyPage(() => import('./pages/Status.jsx'));
const Author = lazyPage(() => import('./pages/Author.jsx'));
const Player = lazyPage(() => import('./pages/Player.jsx'));
const Music = lazyPage(() => import('./pages/Music.jsx'));
const MusicAlbum = lazyPart(() => import('./pages/Music.jsx'), 'MusicAlbum');
const MusicArtist = lazyPart(() => import('./pages/Music.jsx'), 'MusicArtist');
const MusicPlaylist = lazyPart(() => import('./pages/Music.jsx'), 'MusicPlaylist');
const Podcasts = lazyPage(() => import('./pages/Podcasts.jsx'));
const PodcastShow = lazyPart(() => import('./pages/Podcasts.jsx'), 'PodcastShow');
const ComicSeries = lazyPage(() => import('./pages/ComicSeries.jsx'));
const ComicReader = lazyPage(() => import('./pages/ComicReader.jsx'));
const Setup = lazyPage(() => import('./pages/Setup.jsx'));
const Mini = lazyPage(() => import('./pages/Mini.jsx'));

// The page around signing in: one main area, its name as the page's heading
// and the tab's title.
function Shell({ title, children }) {
  useEffect(() => {
    document.title = t('{title} · Bookend', { title });
  }, [title]);
  return (
    <main className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <p className="mb-6 text-center text-2xl font-semibold text-sky-400">Bookend</p>
        <div className="card">
          <h1 className="mb-4 text-lg font-medium">{title}</h1>
          {children}
        </div>
      </div>
    </main>
  );
}

export default function App() {
  const { pathname } = useLocation();
  const [state, setState] = useState(null);
  const [error, setError] = useState(null);
  // The words: the account's language, else the browser's (i18n.js). A new
  // language draws the signed-in pages again (the key); the player carries on.
  const language = useLanguage();
  const wanted = state?.user ? state.user.language || null : undefined;
  useEffect(() => {
    if (wanted !== undefined) setLanguage(pickLanguage(wanted));
  }, [wanted]);

  const refresh = useCallback(async () => {
    try {
      setState(await api('/auth/status'));
      setError(null);
    } catch (e) {
      setError(e.message);
    }
  }, []);

  // The first look, when the app opens (refresh is for later changes).
  useEffect(() => {
    let live = true;
    api('/auth/status').then(
      (found) => {
        if (!live) return;
        setState(found);
        setError(null);
      },
      (e) => live && setError(e.message),
    );
    return () => {
      live = false;
    };
  }, []);

  if (error && !state) {
    return (
      <Shell title={t("Can't reach Bookend")}>
        <p className="text-sm text-zinc-400">{error}</p>
        <button className="btn mt-4" onClick={refresh}>{t('Try again')}</button>
      </Shell>
    );
  }
  if (!state) {
    return (
      <div role="status" aria-label={t('Loading Bookend')} className="flex min-h-screen items-center justify-center text-sky-400">
        <Spinner />
      </div>
    );
  }

  const user = state.user;
  if (!user) {
    return (
      <Shell title={t('Sign in')}>
        <Login onDone={refresh} firstRun={Boolean(state?.first_run)} />
      </Shell>
    );
  }

  // /mini is the pop-out player window: the player alone, no menu.
  const mini = pathname === '/mini';
  return (
    <PlayerProvider mini={mini}>
      {mini ? (
        <PageLoadProblem where={pathname}>
          <Suspense fallback={<PageLoading />}>
            <Mini />
          </Suspense>
        </PageLoadProblem>
      ) : (
        <SignedIn key={language} user={user} onSignedOut={refresh} />
      )}
    </PlayerProvider>
  );
}

// My account, Theme, Language, Keyboard shortcuts, Restart (admins) and Sign out sit
// under the round badge at the top right (components/AccountMenu.jsx).
function TopAccount({ user, onSignedOut }) {
  const [, player] = usePlayer();
  const signOut = async () => {
    await player.closeSession();
    await api('/auth/logout', { method: 'POST' }).catch(() => {});
    onSignedOut();
  };
  return <AccountMenu user={user} onSignOut={signOut} onChanged={onSignedOut} />;
}

// Admins: how many reported problems are open, for the count beside Problems in the menu.
function useOpenReports(user) {
  const [open, setOpen] = useState(0);
  useEffect(() => {
    if (!user.is_admin) return undefined;
    const look = () =>
      api('/admin/reports/count')
        .then((r) => setOpen((r && r.open) || 0))
        .catch(() => {});
    look();
    const timer = window.setInterval(look, 5 * 60 * 1000);
    window.addEventListener(PROBLEMS_CHANGED, look);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener(PROBLEMS_CHANGED, look);
    };
  }, [user.is_admin]);
  return open;
}

// Admins: how many Bookend releases are newer than this one, for the count
// beside System (DESIGN-RULES A7). The server asks GitHub once a day.
function useUpdateCount(user) {
  const [behind, setBehind] = useState(0);
  useEffect(() => {
    if (!user.is_admin) return undefined;
    const look = () =>
      api('/admin/updates')
        .then((r) => setBehind((r && r.behind) || 0))
        .catch(() => {});
    look();
    const timer = window.setInterval(look, 60 * 60 * 1000);
    window.addEventListener(UPDATES_CHANGED, look);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener(UPDATES_CHANGED, look);
    };
  }, [user.is_admin]);
  return behind;
}

// The sidebar's sections, as in Bindarr: what everyone reads and listens to,
// then the Admin section. Settings sits at the bottom (SETTINGS_LINK) and
// holds each person's own choices. The labels are English, marked with N();
// the sidebar (components/Layout.jsx) shows them translated.
export function sectionsFor(user, openReports = 0, hasPodcasts = false, newerReleases = 0) {
  const library = [
    { to: '/', label: N('Home'), icon: HomeIcon, end: true },
    { to: '/library', label: N('Library'), icon: LibraryIcon },
    { to: '/collections', label: N('Collections'), icon: CollectIcon },
    hasPodcasts && { to: '/podcasts', label: N('Podcasts'), icon: PodcastIcon },
    user.sees_comics && { to: '/comics', label: N('Comics'), icon: ComicsIcon },
    (user.kinds || []).includes('music') && { to: '/music', label: N('Music'), icon: MusicIcon },
    { to: '/search', label: N('Search'), icon: SearchIcon },
  ].filter(Boolean);
  // Everything that runs the server, for admins only (DESIGN-RULES Part C).
  const admin = [
    { to: '/users', label: N('Users'), icon: UsersIcon },
    { to: '/connections', label: N('Connections'), icon: PlugIcon },
    { to: '/backups', label: N('Backups'), icon: BackupsIcon },
    { to: '/matching', label: N('Matching'), icon: MatchIcon },
    { to: '/chapters', label: N('Chapters'), icon: ChaptersIcon },
    { to: '/problems', label: N('Problems'), icon: ProblemsIcon, count: openReports },
    { to: '/ratings', label: N('Ratings'), icon: RatingsIcon },
    { to: '/logs', label: N('Logs'), icon: LogsIcon },
    { to: '/system', label: N('System'), icon: SystemIcon, count: newerReleases },
  ];
  return [{ label: N('Library'), links: library }, ...(user.is_admin ? [{ label: N('Admin'), links: admin }] : [])];
}

// An admin page that used to be a Settings tab: its own title over its cards.
function AdminPage({ title, children }) {
  return (
    <div className="space-y-6">
      <h1 className="text-xl font-semibold">{title}</h1>
      {children}
    </div>
  );
}

const SETTINGS_LINK = { to: '/settings', label: N('Settings'), icon: SettingsIcon };

// Whether Audiobookshelf has a podcast library for them (Podcasts shows only then).
function usePodcasts(user) {
  const allowed = (user.kinds || []).includes('podcasts');
  const [has, setHas] = useState(false);
  useEffect(() => {
    if (!allowed) return undefined;
    let live = true;
    api('/podcasts/libraries')
      .then((libs) => live && setHas(Array.isArray(libs) && libs.length > 0))
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [allowed]);
  return allowed && has;
}

// A page only admins may open says so to everyone else (DESIGN-RULES A3.7),
// instead of jumping to Home without a word. `page` is the page's name, translated.
export function AdminOnly({ user, page, children }) {
  if (user.is_admin) return children;
  return (
    <NotAllowed title={t('Only admins can open {page}', { page })}>
      {t("Your account can't change Bookend's settings or tools.")}
    </NotAllowed>
  );
}

// Each kind's words, whole sentences (translated when read: labels()).
const KIND_WORDS = {
  comics: labels({
    unsetTitle: N('Comics: not set up'), server: 'Kavita', need: N('Comics need Kavita. Add it under Admin, Connections.'),
    unset: N("Comics aren't set up on this server yet. Ask whoever runs Bookend."), off: N("Comics aren't turned on for you"),
  }),
  music: labels({
    unsetTitle: N('Music: not set up'), server: 'Navidrome', need: N('Music needs Navidrome. Add it under Admin, Connections.'),
    unset: N("Music isn't set up on this server yet. Ask whoever runs Bookend."), off: N("Music isn't turned on for you"),
  }),
  podcasts: labels({
    unsetTitle: N('Podcasts: not set up'), server: 'Audiobookshelf', need: N('Podcasts come from Audiobookshelf. Add it under Admin, Connections.'),
    unset: N("Podcasts aren't set up on this server yet. Ask whoever runs Bookend."), off: N("Podcasts aren't turned on for you"),
  }),
};

// A kind someone can't see says why: its server isn't connected (admins get
// the button that connects it), or it isn't turned on for their account.
export function KindGate({ user, kind, children }) {
  if ((user.kinds || []).includes(kind)) return children;
  const w = KIND_WORDS[kind];
  if (!(user.server_kinds || [kind]).includes(kind)) {
    return user.is_admin ? (
      <NotSetUp title={w.unsetTitle} to="/connections" button={t('Connect {name}', { name: w.server })}>
        {w.need}
      </NotSetUp>
    ) : (
      <NotSetUp title={w.unsetTitle}>{w.unset}</NotSetUp>
    );
  }
  return (
    <NotAllowed title={w.off}>
      {user.is_admin ? t('Turn it on for your account under Admin, Users.') : t('An admin can turn it on for your account.')}
    </NotAllowed>
  );
}

// While a page's code loads (only the first time it's opened).
function PageLoading() {
  return (
    <div role="status" aria-label={t('Loading')} className="flex justify-center py-16 text-sky-400">
      <Spinner />
    </div>
  );
}

function SignedIn({ user, onSignedOut }) {
  const { pathname } = useLocation();
  const openReports = useOpenReports(user);
  const newerReleases = useUpdateCount(user);
  const hasPodcasts = usePodcasts(user);
  // `page`: the page's name, marked with N() and translated here.
  const admin = (page, element) => <AdminOnly user={user} page={t(page)}>{element}</AdminOnly>;
  const kind = (k, element) => <KindGate user={user} kind={k}>{element}</KindGate>;
  return (
    <ToastProvider>
    <Layout sections={sectionsFor(user, openReports, hasPodcasts, newerReleases)} settings={SETTINGS_LINK} version={version}
      account={<TopAccount user={user} onSignedOut={onSignedOut} />} bottom={<PlayerBar />}>
      <ConnectionBanner />
      <Shortcuts />
      {user.is_admin && !inApp() && <UpdateBanner />}
      {user.is_admin && !inApp() && <SetupReminder />}
      <RetryScope>
      <PageLoadProblem where={pathname}>
      <Suspense fallback={<PageLoading />}>
      <Routes>
        <Route path="/" element={<Home user={user} />} />
        <Route path="/library" element={<Library />} />
        <Route path="/library/:libraryId" element={<Library />} />
        <Route path="/search" element={<Search user={user} />} />
        <Route path="/book/:id" element={<Book user={user} />} />
        <Route path="/report/:id" element={<ReportPage />} />
        <Route path="/collect/:id" element={<CollectPage />} />
        <Route path="/browse" element={<Browse />} />
        <Route path="/cover/:kind/:id" element={<ChooseCover />} />
        <Route path="/cover-set/series/:libraryId/:seriesId" element={<CoverSet />} />
        <Route path="/cover-set/collections/:kind/:id" element={<CoverSet />} />
        <Route path="/collections" element={<Collections user={user} />} />
        <Route path="/collections/automatic" element={admin(N('Automatic collections'), <AutoCollections />)} />
        <Route path="/collections/:kind/:id" element={<Collection user={user} />} />
        <Route path="/series/:libraryId/:seriesId" element={<Series />} />
        <Route path="/author/:id" element={<Author />} />
        <Route path="/player" element={<Player />} />
        <Route path="/read/:id" element={<Reader />} />
        <Route path="/comics" element={kind('comics', <Comics />)} />
        <Route path="/comics/:libraryId" element={kind('comics', <Comics />)} />
        <Route path="/comics/series/:id" element={kind('comics', <ComicSeries />)} />
        <Route path="/comics/read/:chapterId" element={kind('comics', <ComicReader />)} />
        <Route path="/podcasts" element={kind('podcasts', <Podcasts />)} />
        <Route path="/podcasts/show/:id" element={kind('podcasts', <PodcastShow />)} />
        <Route path="/music" element={kind('music', <Music />)} />
        <Route path="/music/:tab" element={kind('music', <Music />)} />
        <Route path="/music/album/:id" element={kind('music', <MusicAlbum />)} />
        <Route path="/music/artist/:id" element={kind('music', <MusicArtist />)} />
        <Route path="/music/playlist/:id" element={kind('music', <MusicPlaylist />)} />
        {/* Settings: a row of tabs, each section its own page (as in Bindarr and The Vault). */}
        <Route path="/settings" element={<Settings user={user} />}>
          <Route index element={<Navigate to="player" replace />} />
          <Route path="player" element={<PlayerSettings />} />
          <Route path="reading" element={<ReadingSettings />} />
          <Route path="appearance" element={<AppearanceSettings />} />
          {/* These moved to the Admin section; old links still land there. */}
          <Route path="users" element={<Navigate to="/users" replace />} />
          <Route path="connections" element={<Navigate to="/connections" replace />} />
          <Route path="backups" element={<Navigate to="/backups" replace />} />
          {/* About moved to My account (and System > Status for admins). */}
          <Route path="about" element={<Navigate to="/account#about" replace />} />
          <Route path="*" element={<NoSuchPage />} />
        </Route>
        <Route path="/account" element={<Account user={user} onDeleted={onSignedOut} />} />
        <Route path="/account/move-over" element={<MoveOver user={user} />} />
        <Route path="/link-tv" element={<LinkTv />} />
        {/* The Admin section's pages (the phone app's More menu opens these addresses too). */}
        <Route path="/users" element={admin(N('Users'), <AdminPage title={t('Users')}><Users user={user} /></AdminPage>)} />
        <Route path="/connections" element={admin(N('Connections'), <AdminPage title={t('Connections')}><Connections /></AdminPage>)} />
        <Route path="/backups" element={admin(N('Backups'), <AdminPage title={t('Backups')}><Backups /></AdminPage>)} />
        <Route path="/setup" element={admin(N('Setup'), <AdminPage title={t('Set up Bookend')}><Setup /></AdminPage>)} />
        <Route path="/matching" element={admin(N('Matching'), <Matching />)} />
        <Route path="/chapters" element={admin(N('Chapters'), <Chapters />)} />
        <Route path="/problems" element={admin(N('Problems'), <Problems />)} />
        <Route path="/reports" element={<Navigate to="/problems" replace />} />
        <Route path="/ratings" element={admin(N('Ratings'), <Ratings />)} />
        <Route path="/logs" element={admin(N('Logs'), <Logs />)} />
        <Route path="/system" element={admin(N('System'), <Navigate to="/system/status" replace />)} />
        <Route path="/system/status" element={admin(N('Status'), <Status />)} />
        <Route path="/system/updates" element={admin(N('Updates'), <Updates />)} />
        <Route path="*" element={<NoSuchPage />} />
      </Routes>
      </Suspense>
      </PageLoadProblem>
      </RetryScope>
    </Layout>
    </ToastProvider>
  );
}
