// Puts Bookend's light or dark look on the page before it first draws, so it
// never flashes the wrong one. src/look.js keeps it right afterwards and
// explains the choice; the names here must match the ones there.
(function () {
  var root = document.documentElement;
  var choice = 'system';
  try {
    var query = new URLSearchParams(window.location.search);
    var fromApp = query.get('look');
    if (query.get('in_app') === '1' && (fromApp === 'light' || fromApp === 'dark')) {
      window.sessionStorage.setItem('bookend.appLook', fromApp);
    }
    choice = window.sessionStorage.getItem('bookend.appLook') || window.localStorage.getItem('bookend.look') || 'system';
  } catch {
    // no storage: follow the device
  }
  var light =
    choice === 'light' ||
    (choice !== 'dark' && Boolean(window.matchMedia) && window.matchMedia('(prefers-color-scheme: light)').matches);
  root.classList.toggle('light', light);
  root.classList.toggle('dark', !light);
  root.style.colorScheme = light ? 'light' : 'dark';
  var bar = document.querySelector('meta[name="theme-color"]');
  if (bar) bar.setAttribute('content', light ? '#ffffff' : '#18181b');
  var manifest = document.querySelector('link[rel="manifest"]');
  if (manifest) manifest.setAttribute('href', light ? 'manifest-light.webmanifest' : 'manifest.webmanifest');
  var touch = document.querySelector('link[rel="apple-touch-icon"]');
  if (touch) touch.setAttribute('href', light ? 'apple-touch-icon-light.png' : 'apple-touch-icon.png');
})();
