import { NavLink } from 'react-router';

// Pills switch between kinds or libraries (DESIGN-RULES C4), with one look on
// every page: Library, Comics and Music. The chosen pill gets the grey
// background and the accent colour, as the sidebar's chosen place does.
// Settings-like pages use underline tabs instead.

const pill = ({ isActive }) =>
  `tab ${isActive ? 'bg-zinc-800 text-sky-400' : 'text-zinc-300 hover:bg-zinc-800/60 hover:text-zinc-50'}`;

export function PillTabs({ label, children }) {
  return (
    <nav className="flex flex-wrap gap-1" aria-label={label}>
      {children}
    </nav>
  );
}

export function PillTab({ to, end, children }) {
  return <NavLink to={to} end={end} className={pill}>{children}</NavLink>;
}
