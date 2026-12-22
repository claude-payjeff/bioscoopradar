// Checks kinderfilms/ in a browser: only children's films, the same ones as in its plain HTML, the ages under
// the title, and tomorrow first in the evening. Usage: node tools/check_kids_page.js http://localhost:8000
// The clock stands on the first day of the data, so the check works with old data too.
const { chromium } = require('playwright');
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const { days } = await (await fetch(`${base}/data/films.json`)).json();
  const browser = await chromium.launch();
  const failures = [];
  const check = (ok, what) => { if (!ok) failures.push(what); };
  const place = { location: { lat: 52.3731, lon: 4.8926, label: 'Amsterdam', source: 'town' }, radiusKm: 15 };
  async function open(path, { hour = 9, width = 390, location = true, stored = {} } = {}) {
    const context = await browser.newContext({ viewport: { width, height: 844 }, locale: 'nl-NL', timezoneId: 'Europe/Amsterdam', serviceWorkers: 'block' });
    const page = await context.newPage();
    await page.clock.setFixedTime(new Date(`${days[0]}T${String(hour).padStart(2, '0')}:00:00+01:00`));
    await page.route(u => u.origin !== new URL(base).origin, r => r.abort());
    page.on('pageerror', e => failures.push(`${path}: page error: ${e.message}`));
    await page.goto(`${base}/privacy/`);
    const key = (await (await fetch(`${base}/app.js`)).text()).match(/STORAGE_KEY_LOC = '([^']+)'/)[1];
    await page.evaluate(s => { for (const [k, v] of Object.entries(s)) localStorage.setItem(k, v); }, { ...(location ? { [key]: JSON.stringify(place) } : {}), ...stored });
    await page.goto(base + path, { waitUntil: 'networkidle' });
    return page;
  }
  const chips = page => page.locator('#activeFilterNotice').isVisible();

  await Promise.all([
    (async () => {
      const page = await open('/kinderfilms/', { location: false });
      check(await page.locator('#pageAges .age-chip').first().isVisible(), 'ages under the title, without a place too');
      check(await page.evaluate(() => state.date) === days[0], 'today in the morning');
      const [app, html] = await page.evaluate(async list => {
        await Promise.all(list.map(loadDay));
        return [[...new Set(list.flatMap(d => getFilteredMovies(d).map(m => m.id)))].sort(),
                [...document.querySelectorAll('#kinderfilms-info h4 a')].map(a => a.getAttribute('href').split('/').at(-2)).sort()];
      }, days);
      check(app.length > 0 && app.join() === html.join(), `the app and the plain HTML show the same films: ${app.filter(x => !html.includes(x))} / ${html.filter(x => !app.includes(x))}`);
      check(await page.evaluate(() => document.documentElement.scrollWidth) <= 390, 'no sideways scrolling');
    })(),
    (async () => {
      const page = await open('/kinderfilms/', { hour: 19 });
      check(await page.evaluate(() => state.date) === days[1], 'tomorrow in the evening');
      check(!await chips(page), 'children’s films is no filter here');
      await page.locator('#filtersBtn').click();
      check(!await page.locator('#kidsToggle').isVisible(), 'no button to turn children’s films off');
    })(),
    (async () => {
      const page = await open('/kinderfilms/', { width: 1280 });
      await page.locator('.age-chip[data-age="AL"]').click();
      check(await chips(page), 'an age is a filter');
      const rated = await page.evaluate(() => getFilteredMovies().every(m => !m.kijkwijzer || m.kijkwijzer === 'AL'));
      check(rated, 'only films for that age');
      await page.locator('#activeFilterNotice [data-action="resetAllFilters"]').click();
      check(!await chips(page) && await page.evaluate(() => state.kidsOnly && !state.age), 'clearing leaves the children’s films');
    })(),
    (async () => {
      const page = await open('/', { width: 1280 });
      check(await page.evaluate(() => !state.kidsOnly) && await page.locator('#kidsToggle').isVisible(), 'the home page keeps its button');
      await page.locator('#kidsToggle').click();
      check(await chips(page) && await page.locator('#agesWide .age-chip').first().isVisible(), 'and its ages');
    })(),
  ]);
  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('kinderfilms/ works as expected');
})().catch(e => { console.error(e); process.exit(1); });
