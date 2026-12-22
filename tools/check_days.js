// Checks that the seven days fit a phone, and the time-of-day buttons, with a made-up programme and a fixed clock.
// Usage: node tools/check_days.js http://localhost:8000   (tests/test_days.py runs it)
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const shots = process.argv[3];
  const real = JSON.parse(fs.readFileSync(path.join(__dirname, '../data/films.json'), 'utf8'));
  const days = ['2027-01-12', '2027-01-13'];
  const times = [['10:30', '14:00', '16:59', '17:00', '20:15', '21:00', '22:30'], ['00:15', '09:00', '19:00']];
  const failures = [];
  const check = (ok, what) => { if (!ok) failures.push(what); };
  const browser = await chromium.launch();
  const open = async clock => {
    const context = await browser.newContext({ viewport: { width: 390, height: 664 }, serviceWorkers: 'block', timezoneId: 'Europe/Amsterdam' });
    await context.clock.setFixedTime(new Date(`2027-01-12T${clock}:00+01:00`));
    await context.route('**/*', route => {
      const url = new URL(route.request().url());
      if (url.origin !== new URL(base).origin) return route.abort();
      if (url.pathname === '/data/films.json') return route.fulfill({ json: { ...real, days, cinemaDays: {}, films: { testfilm: { title: 'Testfilm', language: 'OV', on: [0, 1] } } } });
      const m = url.pathname.match(/^\/data\/days\/(.+)\.json$/);
      if (m) return route.fulfill({ json: { schemaVersion: 3, day: m[1], urlPrefix: {}, shows: { 'kriterion-amsterdam': (times[days.indexOf(m[1])] || []).map(x => ['testfilm', x, 'OV', 'https://example.org/' + x, '']) } } });
      return route.continue();
    });
    const page = await context.newPage();
    page.on('pageerror', e => failures.push(`page error: ${e.message}`));
    await page.goto(`${base}/bioscoop/amsterdam/`, { waitUntil: 'networkidle' });
    return page;
  };
  const shown = page => page.evaluate(() => [...document.querySelectorAll('#contentContainer a[data-go^="kaartjes/"]')].map(a => a.href.split('/').pop()).join(' '));
  const same = (got, want, what) => check(got === want, `${what}: wanted "${want}", got "${got}"`);
  const press = async (page, sel) => { await page.evaluate(s => document.querySelector(s).click(), sel); await page.waitForTimeout(300); };

  let page = await open('09:00');
  for (const width of [390, 375, 360]) {
    await page.setViewportSize({ width, height: 664 });
    const over = await page.evaluate(() => { const d = document.getElementById('dateSelector'); return d.scrollWidth - d.clientWidth; });
    check(over <= 0, `all seven days fit at ${width}px (${over}px over)`);
  }
  await page.setViewportSize({ width: 390, height: 664 });
  if (shots) await page.screenshot({ path: `${shots}/dates.png` });
  await press(page, '.view-btn[data-view="theater"]');
  await press(page, `[data-date="${days[1]}"]`);
  same(await shown(page), '00:15 09:00 19:00', 'the whole day');
  for (const [part, want] of [['morning', '09:00'], ['afternoon', ''], ['evening', '00:15 19:00'], ['late', '00:15']]) {
    await press(page, `[data-part="${part}"]`);
    same(await shown(page), want, `tomorrow, ${part}`);
  }
  same(await page.locator('#activeFilterText').innerText(), 'Laat (vanaf 21:00)', 'the filter chip');
  await press(page, `[data-date="${days[0]}"]`);
  same(await shown(page), '21:00 22:30', 'a time of day stays on when the day changes');
  await press(page, '#activeFilterText button');
  same(await shown(page), times[0].join(' '), 'removing the chip shows the whole day');
  await press(page, '#filtersBtn');
  if (shots) await page.screenshot({ path: `${shots}/days-sheet.png` });
  const wide = await page.evaluate(() => { const g = document.getElementById('dayparts'); return g.scrollWidth - g.clientWidth; });
  check(wide <= 0, `the buttons fit the sheet (${wide}px over)`);

  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('days ok');
})().catch(e => { console.error(e); process.exit(1); });
