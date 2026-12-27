// Pages shown inside the phone apps (the ebook reader, Comics, Settings and
// the rest) drop the website's own header, menu and player bar: the app has
// its own bar with Back and the page's title. The app opens those pages
// through its one-time pass, which adds ?in_app=1; the page remembers it for
// as long as the app's page view is open.

const KEY = 'bookend.inApp';

export function noteInApp(location = window.location, history = window.history) {
  const params = new URLSearchParams(location.search);
  if (params.get('in_app') !== '1') return;
  try {
    window.sessionStorage.setItem(KEY, '1');
  } catch {
    // no storage: the page still opens, with the website's header
  }
  params.delete('in_app');
  const rest = params.toString();
  history.replaceState(history.state, '', `${location.pathname}${rest ? `?${rest}` : ''}${location.hash}`);
}

// A note to the phone app around the page (for now only whether the reader
// is full screen, so the app hides its own bar too). Nothing outside the app.
export function tellApp(message) {
  try {
    if (inApp() && window.ReactNativeWebView) window.ReactNativeWebView.postMessage(JSON.stringify({ bookend: 1, ...message }));
  } catch {
    // the app isn't listening: the page works the same
  }
}

export function inApp() {
  try {
    return window.sessionStorage.getItem(KEY) === '1';
  } catch {
    return false;
  }
}
