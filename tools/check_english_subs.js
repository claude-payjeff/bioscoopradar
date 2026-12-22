// Checks english-subtitles/ and the "Engels ondertiteld" filter in a browser, with a made-up programme.
// Usage: node tools/check_english_subs.js http://localhost:8000   (tests/test_english_subs.py runs it)
const { chromium } = require('playwright');
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const { cinemas } = await (await fetch(`${base}/data/cinemas.json`)).json();
  const cinema = cinemas.find(c => c.city === 'Amsterdam' && c.lat).id;
  const days = ['2026-12-22', '2026-12-23', '2026-12-24'];
  const films = { fjord: { title: 'Fjord', language: 'OV', on: [0, 2] }, other: { title: 'Anders', language: 'OV', on: [0] } };
  const shows = [[['fjord', '19:00', 'OV', 'https://example.org/1'], ['other', '20:00', 'OV', 'https://example.org/2']], [],
                 [['fjord', '18:30', 'OV', 'https://example.org/3', 'ensub'], ['fjord', '21:30', 'OV', 'https://example.org/4']]];
  const browser = await chromium.launch();
  const failures = [];
  const check = (ok, what) => { if (!ok) failures.push(what); };
  async function open(path, width, stored = {}) {
    const context = await browser.newContext({ viewport: { width, height: 844 }, locale: 'nl-NL', timezoneId: 'Europe/Amsterdam', serviceWorkers: 'block' });
    await context.addInitScript(s => { for (const [k, v] of Object.entries(s)) if (localStorage.getItem(k) === null) localStorage.setItem(k, v); }, stored);
    const page = await context.newPage();
    await page.clock.setFixedTime(new Date(`${days[0]}T10:00:00+01:00`));
    await page.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== new URL(base).origin) return route.abort();
      if (url.pathname === '/data/films.json') return route.fulfill({ json: { schemaVersion: 3, updatedAt: `${days[0]}T04:00:00Z`, days, cinemaDays: { [cinema]: [0, 2] }, covered: [cinema], formats: [], specials: [], films } });
      const m = url.pathname.match(/^\/data\/days\/(.+)\.json$/);
      if (m) return route.fulfill({ json: { schemaVersion: 3, day: m[1], urlPrefix: {}, shows: { [cinema]: shows[days.indexOf(m[1])] || [] } } });
      return route.continue();
    });
    page.on('pageerror', e => failures.push(`${path}: page error: ${e.message}`));
    await page.goto(base + path, { waitUntil: 'networkidle' });
    return page;
  }
  const list = page => page.locator('#contentContainer').innerText();
  await Promise.all([
    (async () => {
      const page = await open('/english-subtitles/', 390);
      check(await page.evaluate(() => document.documentElement.lang) === 'en', 'in English by itself');
      check(await page.evaluate(() => state.date) === days[2], 'opens on the first day that has one');
      const text = await list(page);
      check(/18:30/.test(text) && !/21:30/.test(text) && !/Anders/.test(text), `only those showings: ${text.slice(0, 200)}`);
      check(!/English subs/.test(text), 'no label on every showing');
      check(!await page.locator('#activeFilterNotice').isVisible(), 'the subtitles are no filter here');
      check(await page.evaluate(() => document.documentElement.scrollWidth) <= 390, 'no sideways scrolling');
      check(await page.evaluate(() => localStorage.getItem('bioscoopradar_lang_v1')) === null, 'English is not saved as the visitor’s choice');
    })(),
    (async () => {
      const page = await open('/english-subtitles/', 1280, { bioscoopradar_lang_v1: 'nl' });
      check(await page.locator('#pageIntroTitle').innerText() === 'Films met Engelse ondertiteling', 'Dutch for who chose Dutch');
      await page.locator('#filtersBtn').click();
      check(!await page.locator('.lang-btn[data-lang="NL"]').isVisible(), 'no other film language to pick here');
    })(),
    (async () => {
      const page = await open('/', 1280);
      await page.locator(`[data-date="${days[2]}"]`).click();
      await page.locator('#contentContainer').getByText('18:30').first().waitFor({ timeout: 10000 }).catch(() => {});   // that day loads first
      check(/18:30\s+Engels ondertiteld/.test(await list(page)), 'labelled among other showings');
      await page.locator('#filtersBtn').click();
      await page.locator('.lang-btn[data-lang="EN"]').click();
      const text = await list(page);
      check(/18:30/.test(text) && !/21:30/.test(text), 'the filter on the home page');
      check(/Met Engelse ondertiteling/.test(await page.locator('#activeFilterText').innerText()), 'its chip');
      await page.evaluate(() => resetAllFilters());
      check(/21:30/.test(await list(page)), 'cleared');
    })(),
  ]);
  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('English subtitles work as expected');
})().catch(e => { console.error(e); process.exit(1); });
