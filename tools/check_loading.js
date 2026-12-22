// Checks loading: a film page shows its first day without waiting for the other days, also when that
// first day has nothing and a later one does, and nothing jumps when the showtimes arrive.
// Usage: node tools/check_loading.js http://localhost:8000   (tests/test_loading.py runs it)
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const real = JSON.parse(fs.readFileSync(path.join(__dirname, '../data/films.json'), 'utf8'));
  const fid = Object.keys(real.films).find(id => fs.existsSync(path.join(__dirname, `../film/${id}/index.html`)));
  const days = ['2027-01-12', '2027-01-13', '2027-01-14'];
  const EVENING = [14, 15, 16, 17, 18, 19, 20, 21].map(h => `${h}:15`);   // a list longer than the screen
  const failures = [];
  const check = (ok, what) => { if (!ok) failures.push(what); };
  const browser = await chromium.launch();
  const open = async (url, on) => {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block', timezoneId: 'Europe/Amsterdam' });
    await context.clock.setFixedTime(new Date(`${days[0]}T12:00:00+01:00`));
    const page = await context.newPage();
    page.on('pageerror', e => failures.push(`page error: ${e.message}`));
    const asked = {};
    let release;
    const held = new Promise(r => { release = r; });
    await context.route('**/*', async route => {
      const u = new URL(route.request().url());
      if (u.origin !== new URL(base).origin) return route.abort();
      if (u.pathname === '/data/films.json') return route.fulfill({ json: { ...real, days, cinemaDays: {}, films: { [fid]: { title: 'Test film', on } } } });
      const m = u.pathname.match(/^\/data\/days\/(.+)\.json$/);
      if (!m) return route.continue();
      asked[m[1]] = (asked[m[1]] || 0) + 1;
      const i = days.indexOf(m[1]);
      if (i > 0 && on.includes(0)) await held;
      return route.fulfill({ json: { schemaVersion: 3, day: m[1], urlPrefix: {}, shows: on.includes(i) ? { 'kriterion-amsterdam': EVENING.map(time => [fid, time, 'OV']) } : {} } });
    });
    await page.addInitScript(() => {
      window.__shift = 0;
      new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__shift += e.value; }).observe({ type: 'layout-shift', buffered: true });
    });
    await page.goto(base + url);
    const shown = await page.waitForSelector('#contentContainer [data-go]', { timeout: 8000 }).then(() => true, () => false);
    await page.waitForTimeout(300);
    const shift = await page.evaluate(() => window.__shift);
    release();
    await page.waitForTimeout(500);
    await context.close();
    return { shown, shift, asked };
  };
  const [first, later, town] = await Promise.all([open(`/film/${fid}/`, [0, 1, 2]), open(`/film/${fid}/`, [1, 2]), open('/bioscoop/amsterdam/', [0, 1])]);
  check(first.shown, 'a film page shows its first day while the others are still loading');
  check(later.shown, 'a film that starts tomorrow is shown too');
  check(town.shown, 'a town page shows today');
  for (const [name, r] of Object.entries({ first, later, town })) {
    check(r.shift < 0.15, `${name}: the page jumps while loading (${r.shift.toFixed(3)})`);
    check(Object.values(r.asked).every(n => n === 1), `${name}: each day is asked for once: ${JSON.stringify(r.asked)}`);
  }
  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('loading ok');
})().catch(e => { console.error(e); process.exit(1); });
