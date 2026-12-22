// Checks how a showing's language is written in each view, with a made-up programme and a fixed clock.
// Usage: node tools/check_languages.js http://localhost:8000 [folder for screenshots]   (tests/test_language_labels.py runs it)
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const shots = process.argv[3];
  const real = JSON.parse(fs.readFileSync(path.join(__dirname, '../data/films.json'), 'utf8'));
  const day = '2027-01-12';
  const films = {
    dutch: { title: 'Dutch film', language: 'NL', runtime: 90, on: [0] },
    foreign: { title: 'Foreign film', language: 'OV', runtime: 100, on: [0] },
    both: { title: 'Film in both', language: 'MIX', runtime: 95, on: [0] },
    unknown: { title: 'Unknown film', on: [0] },
  };
  const rows = [['dutch', '14:00', 'NL'], ['foreign', '15:00', 'OV'], ['both', '13:00', 'NL'], ['both', '20:00', 'OV'],
    ['both', '15:30', 'NL'], ['unknown', '16:00']];
  const failures = [];
  const same = (got, want, what) => { if (got !== want) failures.push(`${what}: wanted "${want}", got "${got}"`); };
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block', timezoneId: 'Europe/Amsterdam' });
  await context.clock.setFixedTime(new Date(`${day}T09:00:00+01:00`));
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== new URL(base).origin) return route.abort();
    if (url.pathname === '/data/films.json') return route.fulfill({ json: { ...real, days: [day], cinemaDays: {}, films } });
    if (url.pathname.startsWith('/data/days/')) return route.fulfill({ json: { schemaVersion: 3, day, urlPrefix: {}, shows: { 'kriterion-amsterdam': rows } } });
    return route.continue();
  });
  const page = await context.newPage();
  page.on('pageerror', e => failures.push(`page error: ${e.message}`));
  await page.goto(`${base}/bioscoop/amsterdam/`, { waitUntil: 'networkidle' });
  const press = async sel => { await page.evaluate(s => document.querySelector(s).click(), sel); await page.waitForTimeout(300); };
  // For each film: the language words around it, and which times stand under them.
  const labels = () => page.evaluate(() => {
    const words = /Nederlands gesproken en ondertiteld|Nederlands gesproken|Ondertiteld \(OV\)|Taal niet vermeld/g;
    const out = {};
    for (const name of ['Dutch film', 'Foreign film', 'Film in both', 'Unknown film']) {
      const hits = [...document.querySelectorAll('#contentContainer a, #contentContainer span')].filter(e => e.textContent.trim() === name && !e.children.length);
      out[name] = hits.map(e => {
        const box = e.closest('.timeline-row') || e.closest('article[data-film-card]') || e.closest('.border-t');
        return (box.innerText.match(words) || []).join(' | ');
      }).join(' / ');
    }
    return JSON.stringify(out);
  });
  const groups = () => page.evaluate(() => [...document.querySelectorAll('[data-version]')].map(g => `${g.dataset.version}: ${[...g.querySelectorAll('a')].map(a => a.innerText.trim()).join(' ')}`).join(', '));
  const NL = 'Nederlands gesproken', OV = 'Ondertiteld (OV)';

  await press('.view-btn[data-view="now"]');
  same(await labels(), JSON.stringify({ 'Dutch film': NL, 'Foreign film': OV, 'Film in both': `${NL} / ${NL} / ${OV}`, 'Unknown film': '' }), 'by time');
  if (shots) await page.screenshot({ path: `${shots}/lang-time.png`, fullPage: true });
  await press('.view-btn[data-view="movie"]');
  same(await labels(), JSON.stringify({ 'Dutch film': NL, 'Foreign film': OV, 'Film in both': `${NL} en ondertiteld | ${NL} | ${OV}`, 'Unknown film': '' }), 'by film');
  same(await groups(), 'NL: 13:00 15:30, OV: 20:00', 'times by language, by film');
  if (shots) await page.screenshot({ path: `${shots}/lang-film.png`, fullPage: true });
  await press('.view-btn[data-view="theater"]');
  same(await labels(), JSON.stringify({ 'Dutch film': NL, 'Foreign film': OV, 'Film in both': `${NL} | ${OV}`, 'Unknown film': '' }), 'by cinema');
  same(await groups(), 'NL: 13:00 15:30, OV: 20:00', 'times by language, by cinema');
  if (shots) await page.screenshot({ path: `${shots}/lang-cinema.png`, fullPage: true });
  // The filter only shows what is certain.
  const shown = () => page.evaluate(() => [...document.querySelectorAll('#contentContainer .tabular-nums')].map(a => a.innerText.trim()).filter(x => /^\d\d:\d\d$/.test(x)).sort().join(' '));
  await press('[data-lang="NL"]');
  same(await shown(), '13:00 14:00 15:30', 'only Dutch spoken');
  await press('[data-lang="OV"]');
  same(await shown(), '15:00 20:00', 'only original versions');
  await press('[data-lang="ALL"]');
  await press('#filtersBtn');
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 844 });
    const over = await page.evaluate(() => { const g = document.querySelector('.lang-btn').parentElement; return Math.max(g.scrollWidth - g.clientWidth, g.getBoundingClientRect().right - innerWidth); });
    if (over > 0) failures.push(`the language buttons fit the sheet at ${width}px (${over}px over)`);
  }
  if (shots) await page.screenshot({ path: `${shots}/lang-sheet.png` });
  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('languages ok');
})().catch(e => { console.error(e); process.exit(1); });
