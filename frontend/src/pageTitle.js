// The browser tab's title follows the page's top heading (its h1, or that
// heading's data-title): "Collections · Bookend". Set in one place
// (components/Layout.jsx) for every page, and kept up as a page's heading
// changes (a book's name once it's loaded).
import { useEffect } from 'react';
import { t } from './i18n.js';

export function titleFor(root) {
  const h1 = root && root.querySelector('h1');
  const name = h1 && (h1.dataset.title || h1.textContent || '').replace(/\s+/g, ' ').trim();
  return name && name !== 'Bookend' ? t('{title} · Bookend', { title: name }) : 'Bookend';
}

export function useTitleFromHeading(ref) {
  useEffect(() => {
    const root = ref.current;
    if (!root || typeof MutationObserver === 'undefined') return undefined;
    let queued = 0;
    const update = () => {
      queued = 0;
      const title = titleFor(root);
      if (document.title !== title) document.title = title;
    };
    update();
    const watch = new MutationObserver(() => {
      if (!queued) queued = requestAnimationFrame(update);
    });
    watch.observe(root, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ['data-title'] });
    return () => {
      watch.disconnect();
      if (queued) cancelAnimationFrame(queued);
    };
  }, [ref]);
}
