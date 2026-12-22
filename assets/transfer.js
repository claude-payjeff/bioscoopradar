// Moves favourites, saved films and the film pass to another device, with a link or its QR code.
// Loaded by openTransfer() in app.js, only when someone opens this, and uses app.js's own functions.
//
// Everything is in the link itself, behind the "#": browsers never send that part to a server, so there
// is no account and nothing for us to keep. The other device shows what is in the link and adds it only
// after a press on the button; what it already had stays. The place is left out on purpose: people may
// pass such a link on, and where someone lives is nobody's business.
//
// The code: 1_f.<cinema>.<cinema>_s.<film>.<film>~<title>_p.<pass>. Ids are a-z, 0-9 and "-"; a title is
// only there for a film that is on nowhere now, as the other device can't look it up.
const TRANSFER_QR_MAX = 850;      // characters; a fuller code is too fine for a phone to read off a screen
const TRANSFER_TEXT = {
  en: {
    title: 'Move your settings', intro: v => `Put your ${v.what} on another device. No account needed.`,
    scan: "Scan this with the other device's camera", share: 'Share link', copy: 'Copy link',
    tooMuch: "This is too much for a QR code. Send yourself the link instead.",
    notes: 'Your place is not included. Anyone with the link can see what is in it. It is a copy of how things are now: later changes do not follow by themselves.',
    nothing: 'You have no favourite cinemas or saved films here yet. Have you got them on another device? Then open “Move settings” there.',
    haveLink: 'Got a link from another device?', haveLinkText: 'Usually opening it is enough. If you use the site from your home screen, paste it here.',
    paste: 'Paste the link', open: 'Open', wrong: 'This is not a link with Bioscoopradar settings.',
    inTitle: 'Settings from another device', inText: 'This link holds:', stays: 'Whatever is already here stays.',
    add: 'Add', notNow: 'Not now', allHere: 'Everything in this link is already here.', ok: 'OK', added: v => `Added: ${v.what}`,
    cinemas: 'Favourite cinemas', films: 'Saved films', pass: 'Film pass', and: 'and', more: v => `and ${v.n} more`,
    nCinemas: n => `${n} favourite cinema${n === 1 ? '' : 's'}`, nFilms: n => `${n} saved film${n === 1 ? '' : 's'}`, thePass: v => `${v.name} pass`,
  },
  nl: {
    title: 'Instellingen overzetten', intro: v => `Zet je ${v.what} op een ander apparaat. Zonder account.`,
    scan: 'Scan met de camera van je andere apparaat', share: 'Link delen', copy: 'Link kopiëren',
    tooMuch: 'Dit is te veel voor een QR-code. Stuur jezelf de link.',
    notes: 'Je plaats gaat niet mee. Wie de link heeft, kan zien wat erin staat. Het is een kopie van nu: latere wijzigingen gaan niet vanzelf mee.',
    nothing: 'Je hebt hier nog geen favoriete bioscopen of bewaarde films. Heb je die op een ander apparaat? Open dan daar “Instellingen overzetten”.',
    haveLink: 'Heb je een link van een ander apparaat?', haveLinkText: 'Meestal is openen genoeg. Gebruik je de site vanaf je beginscherm, plak de link dan hier.',
    paste: 'Plak de link', open: 'Openen', wrong: 'Dit is geen link met instellingen van Bioscoopradar.',
    inTitle: 'Instellingen van een ander apparaat', inText: 'In deze link staan:', stays: 'Wat hier al staat, blijft staan.',
    add: 'Toevoegen', notNow: 'Niet nu', allHere: 'Alles uit deze link staat hier al.', ok: 'Oké', added: v => `Toegevoegd: ${v.what}`,
    cinemas: 'Favoriete bioscopen', films: 'Bewaarde films', pass: 'Filmpas', and: 'en', more: v => `en nog ${v.n}`,
    nCinemas: n => `${n} favoriete ${n === 1 ? 'bioscoop' : 'bioscopen'}`, nFilms: n => `${n} bewaarde ${n === 1 ? 'film' : 'films'}`, thePass: v => `${v.name}-pas`,
  },
};
const TRANSFER_ID = /^[a-z0-9][a-z0-9-]{0,119}$/;

function tt(key, v) {
  const text = (TRANSFER_TEXT[uiLang] || TRANSFER_TEXT.nl)[key];
  return typeof text === 'function' ? text(v) : text;
}

function transferCode() {
  const plain = text => encodeURIComponent(text).replace(/[._~!'()*]/g, c => `%${c.charCodeAt(0).toString(16).toUpperCase()}`);
  const parts = ['1'];
  const favs = [...favoriteTheaterIds].filter(id => TRANSFER_ID.test(id) && getCinema(id));
  const films = savedFilms.filter(f => TRANSFER_ID.test(f.id));
  if (favs.length) parts.push(['f', ...favs].join('.'));
  if (films.length) parts.push(['s', ...films.map(f => (filmMeta[f.id] ? f.id : `${f.id}~${plain(f.title)}`))].join('.'));
  if (state.pass) parts.push(`p.${state.pass}`);
  return parts.length > 1 ? parts.join('_') : '';
}

// What a code holds, as far as it is valid: links can come from anyone. null when it is no such code.
function readTransferCode(code) {
  const [version, ...parts] = String(code).slice(0, 40000).split('_');
  if (version !== '1') return null;
  const found = { favs: [], films: [], pass: '' };
  for (const part of parts) {
    const [kind, ...items] = part.split('.');
    if (kind === 'f') found.favs = [...new Set(items)].filter(id => TRANSFER_ID.test(id) && getCinema(id));
    if (kind === 'p' && Object.hasOwn(PASSES, items[0] || '')) found.pass = items[0];
    if (kind === 's') {
      const films = new Map();
      for (const item of items.slice(0, MAX_SAVED)) {
        const [id, given] = item.split('~');
        if (!TRANSFER_ID.test(id)) continue;
        let title = '';
        try { title = decodeURIComponent(given || '').trim().slice(0, 150); } catch (e) { /* damaged */ }
        const known = filmMeta[id] && filmMeta[id].title;
        films.set(id, { id, title: known || title || id.replace(/-/g, ' ').replace(/^./, c => c.toUpperCase()) });
      }
      found.films = [...films.values()];
    }
  }
  return found.favs.length || found.films.length || found.pass ? found : null;
}

function transferSummary({ favs, films, pass }) {
  const parts = [];
  if (favs.length) parts.push(tt('nCinemas', favs.length));
  if (films.length) parts.push(tt('nFilms', films.length));
  if (pass) parts.push(tt('thePass', { name: PASSES[pass].name }));
  return parts.length > 1 ? `${parts.slice(0, -1).join(', ')} ${tt('and')} ${parts[parts.length - 1]}` : parts[0] || '';
}

function applyTransfer({ favs, films, pass }) {
  favs.forEach(id => favoriteTheaterIds.add(id));
  savedFilms = [...savedFilms, ...films.filter(f => !isSaved(f.id))].slice(0, MAX_SAVED);
  if (pass) setPass(pass);
  saveFavorites();
  storeSavedFilms();
  decideOwnStart();
  render();
}

// ---- The dialog

const TRANSFER_LOUD = 'px-5 py-3 rounded-xl bg-amber-500 hover:bg-amber-400 text-zinc-950 font-bold text-sm transition';
const TRANSFER_QUIET = 'px-5 py-3 rounded-xl bg-cinema-950 hover:bg-cinema-800 border border-cinema-700 hover:border-amber-400 text-zinc-100 font-semibold text-sm transition';

function transferDialog(title, body) {
  let dialog = document.getElementById('transferDialog');
  if (!dialog) {
    dialog = document.createElement('dialog');
    dialog.id = 'transferDialog';
    dialog.className = 'm-auto p-0 w-[min(28rem,calc(100vw-2rem))] max-h-[90vh] overflow-y-auto rounded-2xl bg-cinema-900 border border-cinema-700 text-zinc-300 shadow-2xl backdrop:bg-black/75';
    dialog.setAttribute('aria-labelledby', 'transferTitle');
    dialog.addEventListener('click', e => { if (e.target === dialog || e.target.closest('[data-close]')) dialog.close(); });
    document.body.append(dialog);
  }
  dialog.innerHTML = `
    <div class="p-5 sm:p-6">
      <div class="flex items-start justify-between gap-3">
        <h2 id="transferTitle" tabindex="-1" class="text-lg font-bold text-white focus:outline-none">${esc(title)}</h2>
        <button data-close class="tap -mt-1 -mr-1 p-1.5 rounded-lg text-zinc-400 hover:text-white hover:bg-cinema-800" aria-label="${esc(t('close'))}"><svg class="w-5 h-5" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24" aria-hidden="true"><path stroke-linecap="round" stroke-linejoin="round" d="M6 18L18 6M6 6l12 12"/></svg></button>
      </div>
      ${body}
    </div>`;
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
  dialog.querySelector('#transferTitle').focus();
  return dialog;
}

// As one path in an SVG, with the white edge that readers need.
function qrSvg(text) {
  const qr = qrcode(0, 'L');
  qr.addData(text, 'Byte');
  qr.make();
  const n = qr.getModuleCount();
  let path = '';
  for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) if (qr.isDark(y, x)) path += `M${x + 4} ${y + 4}h1v1h-1z`;
  return `<svg viewBox="0 0 ${n + 8} ${n + 8}" shape-rendering="crispEdges" role="img" aria-label="QR-code" class="w-full h-auto rounded-xl"><path fill="#fff" d="M0 0h${n + 8}v${n + 8}H0z"/><path d="${path}"/></svg>`;
}

function showTransferOut() {
  const code = transferCode();
  const link = `${new URL(BASE, location.href).href}${TRANSFER_MARK}${code}`;
  const fits = link.length <= TRANSFER_QR_MAX;
  const send = !code ? `<p class="mt-3 text-sm">${esc(tt('nothing'))}</p>` : `
      <p class="mt-2 text-sm">${esc(tt('intro', { what: transferSummary(readTransferCode(code)) }))}</p>
      ${fits ? `<div class="mt-4 mx-auto w-full max-w-80">${qrSvg(link)}</div><p class="mt-2 text-center text-xs text-zinc-400">${esc(tt('scan'))}</p>`
        : `<p class="mt-3 text-sm">${esc(tt('tooMuch'))}</p>`}
      <div class="mt-4 flex flex-col sm:flex-row gap-2.5">
        ${navigator.share ? `<button data-share class="flex-1 ${TRANSFER_LOUD}">${esc(tt('share'))}</button>` : ''}
        <button data-copy class="flex-1 ${navigator.share ? TRANSFER_QUIET : TRANSFER_LOUD}">${esc(tt('copy'))}</button>
      </div>
      <p class="mt-3 text-xs text-zinc-400">${esc(tt('notes'))}</p>`;
  const dialog = transferDialog(tt('title'), `${send}
      <form class="mt-5 pt-4 border-t border-cinema-800">
        <label for="transferPaste" class="block text-sm font-semibold text-white">${esc(tt('haveLink'))}</label>
        <p class="mt-0.5 text-xs text-zinc-400">${esc(tt('haveLinkText'))}</p>
        <div class="mt-2 flex gap-2">
          <input id="transferPaste" type="text" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="${esc(tt('paste'))}" class="flex-1 min-w-0 px-3 py-2.5 rounded-xl bg-cinema-950 border border-cinema-700 text-base sm:text-sm text-white placeholder:text-zinc-400 focus:outline-none focus:border-amber-400">
          <button class="px-4 py-2.5 rounded-xl bg-cinema-800 hover:bg-cinema-700 text-zinc-100 font-semibold text-sm transition">${esc(tt('open'))}</button>
        </div>
        <p id="transferWrong" role="alert" class="mt-2 text-xs text-amber-300 empty:hidden"></p>
      </form>`);
  const on = (selector, event, fn) => dialog.querySelector(selector)?.addEventListener(event, fn);
  on('[data-share]', 'click', () => navigator.share({ title: 'Bioscoopradar', url: link }).catch(() => { /* cancelled */ }));
  on('[data-copy]', 'click', async () => {
    try { await navigator.clipboard.writeText(link); dialog.close(); showToast(t('linkCopied')); } catch (e) { window.prompt(tt('copy'), link); }
  });
  on('form', 'submit', e => {
    e.preventDefault();
    const pasted = dialog.querySelector('#transferPaste').value;
    const at = pasted.indexOf(TRANSFER_MARK);
    const found = at >= 0 && readTransferCode(pasted.slice(at + TRANSFER_MARK.length).trim().split(/\s/)[0]);
    if (found) showTransferIn(found);
    else dialog.querySelector('#transferWrong').textContent = tt('wrong');
  });
}

function showTransferIn(found) {
  const isNew = {
    favs: found.favs.filter(id => !favoriteTheaterIds.has(id)),
    films: found.films.filter(f => !isSaved(f.id)),
    pass: found.pass !== state.pass ? found.pass : '',
  };
  const anyNew = isNew.favs.length || isNew.films.length || isNew.pass;
  const names = list => esc(list.slice(0, 6).join(', ') + (list.length > 6 ? ` ${tt('more', { n: list.length - 6 })}` : ''));
  const row = (label, list) => (list.length ? `<dt class="mt-3 text-xs font-semibold text-zinc-400">${esc(label)}</dt><dd class="text-sm text-white break-words">${names(list)}</dd>` : '');
  const dialog = transferDialog(tt('inTitle'), `
      <p class="mt-2 text-sm">${esc(tt('inText'))}</p>
      <dl>${row(tt('cinemas'), found.favs.map(id => getCinema(id).name))}${row(tt('films'), found.films.map(f => f.title))}${row(tt('pass'), found.pass ? [PASSES[found.pass].name] : [])}</dl>
      <p class="mt-4 text-sm">${esc(tt(anyNew ? 'stays' : 'allHere'))}</p>
      <div class="mt-4 flex gap-2.5">
        ${anyNew ? `<button data-add class="flex-1 ${TRANSFER_LOUD}">${esc(tt('add'))}</button><button data-close class="flex-1 ${TRANSFER_QUIET}">${esc(tt('notNow'))}</button>`
          : `<button data-close class="flex-1 ${TRANSFER_LOUD}">${esc(tt('ok'))}</button>`}
      </div>`);
  dialog.querySelector('[data-add]')?.addEventListener('click', () => {
    applyTransfer(found);
    countUse('overgezet');
    dialog.close();
    showToast(tt('added', { what: transferSummary(isNew) }));
  });
}

// code: what came behind the "#", or '' to send.
function showTransfer(code) {
  if (!code) { countUse('overzetten'); showTransferOut(); return; }
  const found = readTransferCode(code);
  if (found) showTransferIn(found); else showToast(tt('wrong'));
}
