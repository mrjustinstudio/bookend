// Bookend's icons: Lucide (lucide.dev, ISC licence), the same set as our other
// apps (DESIGN-RULES A1.7). Each icon is imported by name, so only these ship.
// The names below are Bookend's own, so pages don't change when an icon does.
import {
  Bookmark,
  BookOpen,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  CircleCheck,
  CircleUserRound,
  CopyPlus,
  Ellipsis,
  Flag,
  Headphones,
  House,
  Image,
  Info,
  Keyboard,
  Languages,
  LayoutPanelLeft,
  LibraryBig,
  List,
  ListOrdered,
  Lock,
  LogOut,
  Maximize,
  Menu,
  Minimize,
  Monitor,
  MonitorCog,
  MonitorSmartphone,
  Moon,
  Music,
  Newspaper,
  PanelLeftClose,
  PanelLeftOpen,
  Pencil,
  Play,
  Plug,
  Power,
  RotateCcw,
  DatabaseBackup,
  Podcast,
  Search,
  Send,
  Settings,
  ShieldCheck,
  SlidersHorizontal,
  Sun,
  Tv,
  Users,
  WandSparkles,
  X,
} from 'lucide-react';

// The rulebook's size is 20 px; drawn with the text colour, hidden from
// screen readers (the button or link around it carries the words).
const icon = (Shape, usual = 20) =>
  function BookendIcon({ size = usual, ...rest }) {
    return <Shape size={size} aria-hidden="true" focusable="false" {...rest} />;
  };

// The sidebar.
export const HomeIcon = icon(House);
export const LibraryIcon = icon(LibraryBig);
export const SearchIcon = icon(Search);
export const MusicIcon = icon(Music);
export const PodcastIcon = icon(Podcast);
export const ComicsIcon = icon(LayoutPanelLeft);
export const UsersIcon = icon(Users);
export const PlugIcon = icon(Plug);
export const BackupsIcon = icon(DatabaseBackup);
// The "…" button that opens a page's other actions.
export const MoreIcon = icon(Ellipsis);
export const ChaptersIcon = icon(ListOrdered);
export const MatchIcon = icon(WandSparkles);
export const RatingsIcon = icon(ShieldCheck);
export const LogsIcon = icon(List);
export const SystemIcon = icon(MonitorCog);
export const SettingsIcon = icon(SlidersHorizontal);
export const AccountIcon = icon(CircleUserRound);
export const SignOutIcon = icon(LogOut);
// The account menu.
export const DevicesIcon = icon(MonitorSmartphone);
export const TvIcon = icon(Tv);
export const SystemLookIcon = icon(Monitor);
export const LightIcon = icon(Sun);
export const DarkIcon = icon(Moon);
export const KeysIcon = icon(Keyboard);
export const LanguageIcon = icon(Languages);
export const RestartIcon = icon(RotateCcw);
export const ShutDownIcon = icon(Power);
export const ProblemsIcon = icon(Flag);
export const MenuIcon = icon(Menu, 24);
export const CloseIcon = icon(X, 24);
export const LeftIcon = icon(ChevronLeft);
export const RightIcon = icon(ChevronRight);
export const CollapseIcon = ({ collapsed, size = 20 }) => {
  const Shape = collapsed ? PanelLeftOpen : PanelLeftClose;
  return <Shape size={size} aria-hidden="true" focusable="false" />;
};

// A book page's buttons.
export const PlayIcon = icon(Play);
export const CheckIcon = icon(Check);
export const CheckedIcon = icon(CircleCheck);
export const CollectIcon = icon(CopyPlus);
export const FixIcon = icon(Pencil);
export const FlagIcon = icon(Flag);
export const PictureIcon = icon(Image);
// Send to Kindle.
export const SendIcon = icon(Send);

// What kinds of a book the library has (the All tab's cards, the versions list).
export const AudiobookIcon = icon(Headphones);
export const EbookIcon = icon(BookOpen);
export const ComicIcon = icon(LayoutPanelLeft);
export const MagazineIcon = icon(Newspaper);

// The readers.
export const GearIcon = icon(Settings);
export const FullScreenIcon = icon(Maximize);
export const LeaveFullScreenIcon = icon(Minimize);
export const BookmarkIcon = ({ size = 20, filled = false }) => (
  <Bookmark size={size} fill={filled ? 'currentColor' : 'none'} aria-hidden="true" focusable="false" />
);

// The states kit (components/States.jsx).
export const AlertIcon = icon(CircleAlert);
export const InfoIcon = icon(Info);
export const LockIcon = icon(Lock);

// Bookend's mark (public/favicon.svg's shapes), in the look in use: the
// colours come from index.css (--mark-tile, --mark-book).
export const BookendMark = ({ size = 28, className = '' }) => (
  <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true" className={className}>
    <rect width="64" height="64" rx="14" fill="var(--mark-tile)" />
    <g fill="var(--mark-book)">
      <path d="M30 19C24 15 16 14 9 16V47C16 45 24 46 30 50Z" />
      <path d="M34 19C40 15 48 14 55 16V47C48 45 40 46 34 50Z" />
    </g>
    <path d="M14 25.5H25M14 31.5H25M14 37.5H22" fill="none" stroke="var(--mark-tile)" strokeWidth="2.4" strokeLinecap="round" />
    <path d="M39.5 26V40L50.5 33Z" fill="var(--mark-tile)" />
  </svg>
);
