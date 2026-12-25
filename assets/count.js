// The visit count of app.js (countVisit), for pages that don't load the app: the page's path and title,
// the website the visitor came from (its address only) and the screen size. No cookies, nothing stored.
// Not for automated browsers, nor for visitors who turned counting off on the privacy page.
(function () {
  let off = navigator.webdriver || location.hostname !== 'bioscoopradar.nl';
  try { off = off || localStorage.getItem('skipgc') === 't'; } catch (e) { /* no storage */ }
  if (off) return;
  const params = new URLSearchParams({
    p: location.pathname, t: document.title, s: [screen.width, screen.height, window.devicePixelRatio || 1].join(','),
    rnd: Math.random().toString(36).slice(2),
  });
  try {
    const ref = document.referrer && new URL(document.referrer);
    if (ref && ref.origin !== location.origin) params.set('r', ref.origin + '/');
  } catch (e) { /* no or odd referrer */ }
  const hit = 'https://bioscoopradar.goatcounter.com/count?' + params;
  try {
    if (!(navigator.sendBeacon && navigator.sendBeacon(hit))) fetch(hit, { method: 'POST', mode: 'no-cors', keepalive: true }).catch(() => {});
  } catch (e) { /* counting must never break the page */ }
})();
