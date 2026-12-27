import { useCallback, useEffect, useState } from 'react';
import { Navigate, Route, Routes, useLocation } from 'react-router';
import { api } from './api.js';
import Login from './pages/Login.jsx';
import Home from './pages/Home.jsx';
import Account from './pages/Account.jsx';
import LinkTv from './pages/LinkTv.jsx';
import Logs from './pages/Logs.jsx';
import Connections from './pages/Connections.jsx';
import Users from './pages/Users.jsx';
import Chapters from './pages/Chapters.jsx';
import Matching from './pages/Matching.jsx';
import Reports, { REPORTS_CHANGED } from './pages/Reports.jsx';
import ReportPage from './pages/ReportPage.jsx';
import Collections from './pages/Collections.jsx';
import Collection from './pages/Collection.jsx';
import AutoCollections from './pages/AutoCollections.jsx';
import CollectPage from './pages/CollectPage.jsx';
import Browse from './pages/Browse.jsx';
import ChooseCover from './pages/ChooseCover.jsx';
import CoverSet from './pages/CoverSet.jsx';
import Reader from './pages/Reader.jsx';
import Library from './pages/Library.jsx';
import Search from './pages/Search.jsx';
import Book from './pages/Book.jsx';
import Series from './pages/Series.jsx';
import Settings, { AboutSettings, PlayerSettings, ReadingSettings } from './pages/Settings.jsx';
import Author from './pages/Author.jsx';
import Player from './pages/Player.jsx';
import Comics from './pages/Comics.jsx';
import ComicSeries from './pages/ComicSeries.jsx';
import ComicReader from './pages/ComicReader.jsx';
import Mini from './pages/Mini.jsx';
import PlayerBar from './player/PlayerBar.jsx';
import Layout from './components/Layout.jsx';
import AccountMenu from './components/AccountMenu.jsx';
import {
  ChaptersIcon,
  CollectIcon,
  ComicsIcon,
  HomeIcon,
  LibraryIcon,
  LogsIcon,
  MatchIcon,
  ReportsIcon,
  SearchIcon,
  SettingsIcon,
} from './components/icons.jsx';
// The website's version is its package's (frontend/package.json), the same
// number as the server's: the release workflow refuses a tag where they differ.
import { version } from '../package.json';
import { PlayerProvider, usePlayer } from './player/PlayerContext.jsx';

function Shell({ title, children }) {
  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <h1 className="mb-6 text-center text-2xl font-semibold text-sky-400">Bookend</h1>
        <div className="card">
          <h2 className="mb-4 text-lg font-medium">{title}</h2>
          {children}
        </div>
      </div>
    </div>
  );
}

export default function App() {
  const { pathname } = useLocation();
  const [state, setState] = useState(null);
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    try {
      setState(await api('/auth/status'));
      setError(null);
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  if (error && !state) {
    return (
      <Shell title="Can't reach Bookend">
        <p className="text-sm text-zinc-400">{error}</p>
        <button className="btn mt-4" onClick={refresh}>Try again</button>
      </Shell>
    );
  }
  if (!state) return <p className="p-8 text-zinc-400">Loading…</p>;

  const user = state.user;
  if (!user) {
    return (
      <Shell title="Sign in">
        <Login onDone={refresh} firstRun={Boolean(state?.first_run)} />
      </Shell>
    );
  }

  // /mini is the pop-out player window: the player alone, no menu.
  const mini = pathname === '/mini';
  return (
    <PlayerProvider mini={mini}>
      {mini ? <Mini /> : <SignedIn user={user} onSignedOut={refresh} />}
    </PlayerProvider>
  );
}

// My account, Your devices, Link a TV and Sign out sit under the round badge
// at the top right (components/AccountMenu.jsx), as in the phone app.
function TopAccount({ user, onSignedOut }) {
  const [, player] = usePlayer();
  const signOut = async () => {
    await player.closeSession();
    await api('/auth/logout', { method: 'POST' }).catch(() => {});
    onSignedOut();
  };
  return <AccountMenu user={user} onSignOut={signOut} />;
}

// Admins: how many reports are open, for the count beside Reports in the menu.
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
    window.addEventListener(REPORTS_CHANGED, look);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener(REPORTS_CHANGED, look);
    };
  }, [user.is_admin]);
  return open;
}

// The sidebar's sections, as in Bindarr: what everyone reads and listens to,
// then the admins' tools. Settings sits at the bottom (SETTINGS_LINK); Users
// and Connections are sections of Settings.
export function sectionsFor(user, openReports = 0) {
  const library = [
    { to: '/', label: 'Home', icon: HomeIcon, end: true },
    { to: '/library', label: 'Library', icon: LibraryIcon },
    { to: '/collections', label: 'Collections', icon: CollectIcon },
    user.sees_comics && { to: '/comics', label: 'Comics', icon: ComicsIcon },
    { to: '/search', label: 'Search', icon: SearchIcon },
  ].filter(Boolean);
  const tools = [
    { to: '/matching', label: 'Matching', icon: MatchIcon },
    { to: '/chapters', label: 'Chapters', icon: ChaptersIcon },
    { to: '/reports', label: 'Reports', icon: ReportsIcon, count: openReports },
    { to: '/logs', label: 'Logs', icon: LogsIcon },
  ];
  return [{ label: 'Library', links: library }, ...(user.is_admin ? [{ label: 'Tools', links: tools }] : [])];
}

const SETTINGS_LINK = { to: '/settings', label: 'Settings', icon: SettingsIcon };

function SignedIn({ user, onSignedOut }) {
  const openReports = useOpenReports(user);
  return (
    <Layout sections={sectionsFor(user, openReports)} settings={SETTINGS_LINK} version={version}
      account={<TopAccount user={user} onSignedOut={onSignedOut} />} bottom={<PlayerBar />}>
      <Routes>
        <Route path="/" element={<Home user={user} />} />
        <Route path="/library" element={<Library />} />
        <Route path="/library/:libraryId" element={<Library />} />
        <Route path="/search" element={<Search />} />
        <Route path="/book/:id" element={<Book user={user} />} />
        <Route path="/report/:id" element={<ReportPage />} />
        <Route path="/collect/:id" element={<CollectPage />} />
        <Route path="/browse" element={<Browse />} />
        <Route path="/cover/:kind/:id" element={<ChooseCover />} />
        <Route path="/cover-set/series/:libraryId/:seriesId" element={<CoverSet />} />
        <Route path="/cover-set/collections/:kind/:id" element={<CoverSet />} />
        <Route path="/collections" element={<Collections user={user} />} />
        {user.is_admin && <Route path="/collections/automatic" element={<AutoCollections />} />}
        <Route path="/collections/:kind/:id" element={<Collection user={user} />} />
        <Route path="/series/:libraryId/:seriesId" element={<Series />} />
        <Route path="/author/:id" element={<Author />} />
        <Route path="/player" element={<Player />} />
        <Route path="/read/:id" element={<Reader />} />
        {user.sees_comics && (
          <>
            <Route path="/comics" element={<Comics />} />
            <Route path="/comics/:libraryId" element={<Comics />} />
            <Route path="/comics/series/:id" element={<ComicSeries />} />
            <Route path="/comics/read/:chapterId" element={<ComicReader />} />
          </>
        )}
        {/* Settings: a row of tabs, each section its own page (as in Bindarr and The Vault). */}
        <Route path="/settings" element={<Settings user={user} />}>
          <Route index element={<Navigate to="player" replace />} />
          <Route path="player" element={<PlayerSettings />} />
          <Route path="reading" element={<ReadingSettings />} />
          {user.is_admin && <Route path="users" element={<Users user={user} />} />}
          {user.is_admin && <Route path="connections" element={<Connections />} />}
          <Route path="about" element={<AboutSettings />} />
          <Route path="*" element={<Navigate to="/settings/player" replace />} />
        </Route>
        <Route path="/account" element={<Account user={user} onDeleted={onSignedOut} />} />
        <Route path="/link-tv" element={<LinkTv />} />
        {/* The old addresses, which the phone app's More menu and bookmarks still use. */}
        {user.is_admin && <Route path="/users" element={<Navigate to="/settings/users" replace />} />}
        {user.is_admin && <Route path="/connections" element={<Navigate to="/settings/connections" replace />} />}
        {user.is_admin && <Route path="/matching" element={<Matching />} />}
        {user.is_admin && <Route path="/chapters" element={<Chapters />} />}
        {user.is_admin && <Route path="/reports" element={<Reports />} />}
        {user.is_admin && <Route path="/logs" element={<Logs />} />}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Layout>
  );
}
