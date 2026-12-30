import { Link } from 'react-router';
import { progressFraction, withWidth } from '../format.js';
import { AudiobookIcon, ComicIcon, EbookIcon, MagazineIcon } from './icons.jsx';
import { N, t } from '../i18n.js';

// The kinds a book can be in the library as, in the order the All tab shows them.
export const FORMATS = {
  audiobook: { label: N('Audiobook'), Icon: AudiobookIcon },
  ebook: { label: N('Ebook'), Icon: EbookIcon },
  comic: { label: N('Comic'), Icon: ComicIcon },
  magazine: { label: N('Magazine'), Icon: MagazineIcon },
};

// Their names, translated.
export function formatLabels(formats) {
  return (formats || []).filter((f) => FORMATS[f]).map((f) => t(FORMATS[f].label));
}

// Small icons on a card's cover: which kinds the library has this book as.
export function FormatIcons({ formats }) {
  const shown = (formats || []).filter((f) => FORMATS[f]);
  if (shown.length === 0) return null;
  return (
    <span className="absolute right-1 bottom-1 flex gap-1 rounded-md bg-zinc-950/85 px-1.5 py-1 text-zinc-100"
      title={formatLabels(shown).join(', ')} aria-hidden="true" data-testid="formats">
      {shown.map((f) => {
        const { Icon } = FORMATS[f];
        return <Icon key={f} size={16} />;
      })}
    </span>
  );
}

// Where a card opens: a comic series, or the book page.
export function cardPath(book) {
  return book.source === 'kavita' ? `/comics/series/${book.id}` : `/book/${book.id}`;
}

export function Cover({ src, title, width = 400, className = '' }) {
  if (src) {
    return (
      <img src={withWidth(src, width)} alt="" loading="lazy"
        className={`aspect-square w-full rounded-md bg-zinc-800 object-contain ${className}`} />
    );
  }
  // Hidden from screen readers like the picture it stands for (alt=""): the title is always
  // written beside it, and a card's name is the words it shows.
  return (
    <div aria-hidden="true" className={`flex aspect-square w-full items-center justify-center rounded-md bg-zinc-800 p-2 text-center text-xs text-zinc-400 ${className}`}>
      {title}
    </div>
  );
}

export function ProgressBar({ progress }) {
  const fraction = progressFraction(progress);
  if (!fraction) return null;
  return (
    <div className="h-1 w-full overflow-hidden rounded-sm bg-zinc-800" aria-hidden="true">
      <div className={`h-full ${progress.finished ? 'bg-emerald-500' : 'bg-sky-500'}`}
        style={{ width: `${Math.round(fraction * 100)}%` }} />
    </div>
  );
}

export default function BookCard({ book }) {
  const kinds = formatLabels(book.formats);
  // Named by the words it shows (title, then author), so someone using voice control can say
  // them. The format icons are pictures: their names are read out after the title.
  return (
    <Link to={cardPath(book)} className="group block space-y-1">
      <div className="relative">
        <Cover src={book.cover} title={book.title} />
        <FormatIcons formats={book.formats} />
      </div>
      <ProgressBar progress={book.progress} />
      <p className="line-clamp-2 text-sm font-medium group-hover:text-sky-400">
        {book.title}
        {kinds.length > 0 && <span className="sr-only"> ({kinds.join(', ')})</span>}
      </p>
      {book.author && <p className="line-clamp-1 text-xs text-zinc-400">{book.author}</p>}
    </Link>
  );
}

export function BookGrid({ books }) {
  return (
    <div className="cover-grid">
      {books.map((b) => (
        <BookCard key={`${b.source || 'abs'}-${b.id}`} book={b} />
      ))}
    </div>
  );
}
