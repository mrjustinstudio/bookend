// Line icons for the sidebar (24 × 24, drawn with the text colour).

function Line({ children, size = 22 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {children}
    </svg>
  );
}

export const HomeIcon = () => <Line><path d="M3 11.5 12 4l9 7.5" /><path d="M5.5 10v9.5h13V10" /></Line>;
export const LibraryIcon = () => (
  <Line><path d="M4.5 4.5H8v15H4.5zM10 4.5h3.5v15H10z" /><path d="m15.5 5.5 3.4-.9 2.6 14.4-3.4.9z" /></Line>
);
export const SearchIcon = () => <Line><circle cx="10.5" cy="10.5" r="6" /><path d="m15 15 5 5" /></Line>;
export const ComicsIcon = () => <Line><rect x="3.5" y="3.5" width="17" height="17" rx="1.5" /><path d="M3.5 11h9M12.5 3.5v17" /></Line>;
export const UsersIcon = () => (
  <Line><circle cx="9" cy="8.5" r="3.2" /><path d="M3 19.5c.6-3.3 3-5 6-5s5.4 1.7 6 5" /><path d="M15.5 5.6a3.1 3.1 0 0 1 0 6M17.5 14.8c1.8.6 3 2.2 3.5 4.7" /></Line>
);
export const PlugIcon = () => <Line><path d="M9 3.5v4M15 3.5v4" /><path d="M6.5 7.5h11v3.5a5.5 5.5 0 0 1-11 0z" /><path d="M12 16.5v4" /></Line>;
export const ChaptersIcon = () => <Line><path d="M3.5 12h17" /><path d="M7 7.5v9M12 7.5v9M17 7.5v9" /></Line>;
export const MatchIcon = () => <Line><path d="m4.5 19.5 10-10" /><path d="M15.5 4v3.5M13.75 5.75h3.5M19.5 9.5v2.5M18.25 10.75h2.5" /></Line>;
export const LogsIcon =() => <Line><path d="M8 6.5h12M8 12h12M8 17.5h12" /><path d="M4 6.5h.01M4 12h.01M4 17.5h.01" /></Line>;
export const SettingsIcon = () => (
  <Line><path d="M4 6.5h9M17 6.5h3M4 12h3M11 12h9M4 17.5h11M19 17.5h1" /><circle cx="15" cy="6.5" r="2" /><circle cx="9" cy="12" r="2" /><circle cx="17" cy="17.5" r="2" /></Line>
);
export const AccountIcon = () => <Line><circle cx="12" cy="12" r="8.5" /><circle cx="12" cy="10" r="3" /><path d="M6.5 18.2c1.2-2 3.1-3 5.5-3s4.3 1 5.5 3" /></Line>;
export const SignOutIcon = () => <Line><path d="M14 4.5H5.5v15H14" /><path d="M10 12h10M16.5 8.5 20 12l-3.5 3.5" /></Line>;
// A book page's buttons.
export const PlayIcon = ({ size = 20 }) => <Line size={size}><path d="M7 4.5v15l12-7.5z" /></Line>;
export const CheckIcon = ({ size = 20 }) => <Line size={size}><path d="m4.5 12.5 5 5 10-11" /></Line>;
export const CheckedIcon = ({ size = 20 }) => (
  <Line size={size}><circle cx="12" cy="12" r="8.5" /><path d="m8 12.3 2.8 2.8L16.5 9" /></Line>
);
export const CollectIcon = ({ size = 20 }) => (
  <Line size={size}><path d="M7.5 3.5h11a2 2 0 0 1 2 2v11" /><rect x="3.5" y="7" width="13.5" height="13.5" rx="2" /><path d="M10.25 10.5v6.5M7 13.75h6.5" /></Line>
);
export const FixIcon = ({ size = 20 }) => (
  <Line size={size}><path d="M15.5 4.5 19.5 8.5 9 19H5v-4z" /><path d="m13 7 4 4" /></Line>
);
export const FlagIcon = ({ size = 20 }) => <Line size={size}><path d="M5.5 20.5v-16" /><path d="M5.5 4.5h11l-2.5 4 2.5 4h-11" /></Line>;
export const PictureIcon = ({ size = 20 }) => (
  <Line size={size}><rect x="3.5" y="4.5" width="17" height="15" rx="1.5" /><circle cx="9" cy="10" r="1.75" /><path d="m4 18 5.5-5 3.5 3 2.5-2 4.5 4" /></Line>
);
// Send to Kindle: an arrow into a tablet.
export const SendIcon = ({ size = 20 }) => (
  <Line size={size}><rect x="6" y="3.5" width="12" height="17" rx="1.8" /><path d="M12 7.5v7M9.25 11.75 12 14.5l2.75-2.75" /><path d="M10.5 17.5h3" /></Line>
);

// What kinds of a book the library has (the All tab's cards, the versions list).
export const AudiobookIcon = ({ size = 22 }) => (
  <Line size={size}><path d="M4.5 14v-2a7.5 7.5 0 0 1 15 0v2" /><rect x="3.5" y="13.5" width="4" height="6.5" rx="1.2" /><rect x="16.5" y="13.5" width="4" height="6.5" rx="1.2" /></Line>
);
export const EbookIcon = ({ size = 22 }) => (
  <Line size={size}><path d="M12 6.5c-1.8-1.3-4.5-2-8-2v13c3.5 0 6.2.7 8 2 1.8-1.3 4.5-2 8-2v-13c-3.5 0-6.2.7-8 2z" /><path d="M12 6.5v13" /></Line>
);
export const ComicIcon = ({ size = 22 }) => (
  <Line size={size}><rect x="3.5" y="3.5" width="17" height="17" rx="1.5" /><path d="M3.5 11h9M12.5 3.5v17" /></Line>
);
export const MagazineIcon = ({ size = 22 }) => (
  <Line size={size}><rect x="5" y="3.5" width="14" height="17" rx="1.2" /><path d="M8 7.5h8M8 11h3.5M8 14.5h3.5M14 11h2v3.5h-2z" /></Line>
);
export const ReportsIcon = () => <Line><path d="M5.5 20.5v-16" /><path d="M5.5 4.5h11l-2.5 4 2.5 4h-11" /></Line>;
export const MenuIcon = () => <Line size={24}><path d="M4 7h16M4 12h16M4 17h16" /></Line>;
export const CloseIcon = () => <Line size={24}><path d="m6 6 12 12M18 6 6 18" /></Line>;
export const CollapseIcon = ({ collapsed }) => (
  <Line><rect x="3.5" y="4.5" width="17" height="15" rx="1.5" /><path d="M9 4.5v15" />
    <path d={collapsed ? 'm13 10 2 2-2 2' : 'm15 10-2 2 2 2'} /></Line>
);

// A gear: eight teeth around a ring (the readers' settings button).
function gearPath(teeth = 8, outer = 9.5, inner = 7) {
  const step = (Math.PI * 2) / teeth;
  const at = (r, a) => `${(12 + r * Math.cos(a)).toFixed(2)} ${(12 + r * Math.sin(a)).toFixed(2)}`;
  const points = [];
  for (let i = 0; i < teeth; i += 1) {
    const a = i * step - Math.PI / 2;
    points.push(at(inner, a - step * 0.3), at(outer, a - step * 0.16), at(outer, a + step * 0.16), at(inner, a + step * 0.3));
  }
  return `M${points.join('L')}Z`;
}
const GEAR = gearPath();
export const GearIcon = ({ size = 22 }) => <Line size={size}><path d={GEAR} /><circle cx="12" cy="12" r="3" /></Line>;
// Four corners pointing out: fill the screen.
export const FullScreenIcon = ({ size = 22 }) => <Line size={size}><path d="M4 9V4h5M15 4h5v5M20 15v5h-5M9 20H4v-5" /></Line>;
// Four corners pointing in: leave full screen.
export const LeaveFullScreenIcon = ({ size = 22 }) => <Line size={size}><path d="M9 4v5H4M20 9h-5V4M15 20v-5h5M4 15h5v5" /></Line>;
