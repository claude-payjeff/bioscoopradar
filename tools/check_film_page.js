// Checks that a film page never blames filters the visitor didn't set: with a place chosen where the
// film isn't on, it lists the next showings elsewhere. Usage: node tools/check_film_page.js http://localhost:8000
// The programme is made up here, so the check doesn't depend on today's data.
// tests/test_film_page.py runs it when Playwright is there.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const root = path.join(__dirname, '..');
  const film = fs.readdirSync(path.join(root, 'film')).find(f => {
    const file = path.join(root, 'film', f, 'index.html');
    return fs.existsSync(file) && fs.readFileSync(file, 'utf8').includes('id="film-info"');
  });
  const iso = n => { const d = new Date(); d.setDate(d.getDate() + n); return [d.getFullYear(), d.getMonth() + 1, d.getDate()].map(x => String(x).padStart(2, '0')).join('-'); };
  const days = [iso(0), iso(1), iso(2), iso(3)];
  const real = JSON.parse(fs.readFileSync(path.join(root, 'data/films.json'), 'utf8'));
  const failures = [];
  const browser = await chromium.launch();
  const open = async (shows, storage = {}) => {     // shows: { place in days: { cinema: rows } }
    const context = await browser.newContext({ viewport: { width: 390, height: 664 }, serviceWorkers: 'block' });
    await context.addInitScript(s => { for (const [k, v] of Object.entries(s)) localStorage.setItem(k, v); }, storage);
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== new URL(base).origin) return route.abort();
      if (url.pathname === '/data/films.json') {
        return route.fulfill({ json: { ...real, days, cinemaDays: {}, films: { [film]: { title: 'Testfilm', language: 'OV', on: Object.keys(shows).map(Number) } } } });
      }
      const m = url.pathname.match(/^\/data\/days\/(.+)\.json$/);
      if (m) return route.fulfill({ json: { schemaVersion: 3, day: m[1], urlPrefix: {}, shows: shows[days.indexOf(m[1])] || {} } });
      return route.continue();
    });
    const page = await context.newPage();
    page.on('pageerror', e => failures.push(`page error: ${e.message}`));
    await page.goto(`${base}/film/${film}/`, { waitUntil: 'networkidle' });
    return page;
  };
  const text = page => page.evaluate(() => document.querySelector('main').innerText);
  const check = (ok, what) => { if (!ok) failures.push(what); };
  const row = (time, n) => [film, time, 'OV', `https://example.org/${n}`, ''];
  const key = (fs.readFileSync(path.join(root, 'app.js'), 'utf8').match(/STORAGE_KEY_LOC = '([^']+)'/) || [])[1];
  const place = { [key]: JSON.stringify({ location: { lat: 52.3731, lon: 4.8926, label: 'Amsterdam', source: 'town' }, radiusKm: 15 }) };
  const [far, near] = process.argv.slice(3);

  // Only far away: the next day there, both times, a ticket link and a share button for that day.
  let page = await open({ 1: { [far]: [row('20:15', 1), row('17:00', 2)] }, 2: { [far]: [row('21:00', 3)] } }, place);
  let t = await text(page);
  check(/niet binnen 15 km van Amsterdam/.test(t), `says it is not on nearby: ${t.slice(0, 300)}`);
  check(/17:00[\s\S]*20:15/.test(t) && !/21:00/.test(t), 'the first day only, in order');
  check(!/filters/i.test(t), 'filters are not blamed');
  check(await page.locator('#nextShowings a[data-go^="kaartjes/"]').count() === 2, 'two counted ticket links');
  check(await page.locator(`#nextShowings [data-day="${days[1]}"]`).count() > 0, 'share button carries that day');
  await page.locator('#nextShowings [data-action="openShowing"]').first().click();
  check(/17:00/.test(await page.locator('#showingBody').innerText()), 'the showing opens');

  // On nearby later in the week: opens on that day; another day lists the next one nearby only.
  page = await open({ 1: { [far]: [row('20:15', 1)] }, 2: { [near]: [row('19:00', 2)] } }, place);
  check(/19:00/.test(await text(page)) && await page.locator('#nextShowings').count() === 0, 'opens on the first day nearby');
  await page.locator(`[data-date="${days[1]}"]`).click();
  await page.waitForSelector('#nextShowings', { timeout: 5000 }).catch(() => {});
  t = await text(page);
  check(/Eerstvolgende/.test(t) && /19:00/.test(t) && !/20:15/.test(t), `next showing nearby: ${t.slice(0, 300)}`);

  // On nowhere: says so, without buttons that can't help.
  page = await open({}, place);
  t = await text(page);
  check(/Geen voorstellingen meer bekend/.test(t) && !/Filters wissen|Zoek verder weg/.test(t), `film over: ${t.slice(0, 300)}`);

  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('film page ok');
})().catch(e => { console.error(e); process.exit(1); });
