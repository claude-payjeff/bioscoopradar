// Larger text, for visitors who chose it with A+ in the header (setLargeText in app.js). Its own small
// file, loaded before the page is drawn: from app.js the page would first show small and then jump.
try {
  if (localStorage.getItem('bioscoopradar_text_v1') === 'large') document.documentElement.classList.add('large-text');
} catch (e) { /* no storage: the normal size */ }
