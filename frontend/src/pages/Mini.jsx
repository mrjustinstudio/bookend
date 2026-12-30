import { useEffect, useLayoutEffect, useRef } from 'react';
import { useLocation, useNavigate } from 'react-router';
import { fitWindow } from '../player/fitWindow.js';
import { miniHome, POPOUT_LAYOUTS, POPOUT_NAME, readMiniQuery, saveLayout } from '../player/link.js';
import { usePlayer } from '../player/PlayerContext.jsx';
import Player from './Player.jsx';
import { t, useLanguage } from '../i18n.js';

// Keeps the pop-out window exactly the size of what's in it: on opening,
// when the shape changes, and whenever the content grows or shrinks (the
// chapter list opening, a longer title). Only in the pop-out window itself.
function useFitWindow(ref, layout, ready) {
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || !ready || window.name !== POPOUT_NAME) return undefined;
    const page = document.documentElement;
    let width = POPOUT_LAYOUTS[layout].width;
    const fit = () => {
      const { capped } = fitWindow(window, el.getBoundingClientRect().height, width);
      width = null;
      page.style.overflowX = 'hidden';
      page.style.overflowY = capped ? 'auto' : 'hidden';
    };
    fit();
    if (typeof ResizeObserver === 'undefined') return undefined;
    const observer = new ResizeObserver(() => fit());
    observer.observe(el);
    return () => observer.disconnect();
  }, [ref, layout, ready]);
}

// The pop-out player window: only the player, sized for a small window, tall
// or wide. It starts the book from the place the main window was at, then
// drops that place from the address so a reload picks up from the last saved
// place.
export default function Mini() {
  const [state, player] = usePlayer();
  const { search } = useLocation();
  const navigate = useNavigate();
  const started = useRef(false);
  const content = useRef(null);
  const { item, layout } = readMiniQuery(search);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const query = readMiniQuery(search);
    if (!query.item) return;
    player.start(query.item, { at: query.at, autoplay: query.play });
    navigate(miniHome(query.item, query.layout), { replace: true });
  }, [player, search, navigate]);

  const title = state.session ? state.session.title : null;
  // The window's title follows the language too.
  const language = useLanguage();
  useEffect(() => {
    document.title = title ? t('{title} · Bookend', { title }) : t('Bookend player');
  }, [title, language]);

  useFitWindow(content, layout, !state.loading);

  const changeLayout = (next) => {
    saveLayout(next);
    navigate(miniHome(state.session?.item_id || item, next), { replace: true });
  };

  return (
    <main ref={content} className={layout === 'wide' ? 'px-4 py-3' : 'px-4 py-5'}>
      <Player mini layout={layout} onLayout={changeLayout} />
    </main>
  );
}
