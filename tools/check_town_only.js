// Checks "Alleen Utrecht" in the distance menu: only the cinemas in the chosen town itself, not the towns
// around it. With made-up showings, so it doesn't depend on what is playing.
// Usage: node tools/check_town_only.js http://localhost:8000   (tests/test_town_only.py runs it)
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const real = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'data', 'films.json')));
  const failures = [];
  const browser = await chromium.launch();
  const day = n => { const d = new Date(); d.setHours(12, 0, 0, 0); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
  const days = [0, 1, 2].map(day);
  const film = [['film', '20:00', 'OV', 'https://t.example/1']];
  const shows = { 'springhaver-utrecht': film, 'cinelounge-houten': film, 'figi-zeist': [['zeist', '19:00', 'OV', 'https://t.example/2']], 'vue-den-bosch-s-hertogenbosch': film, 'pathe-spuimarkt-den-haag': film };
  const films = { film: { title: 'Overal', on: [1] }, zeist: { title: 'Zeister film', on: [1] } };
  const UTRECHT = { label: 'Utrecht', lat: 52.0907, lon: 5.1214, source: 'city' };
  const open = async (width, { url = '/', place = UTRECHT, km = 15 } = {}) => {
    const context = await browser.newContext({ viewport: { width, height: 800 }, serviceWorkers: 'block' });
    await context.route('**/*', r => {
      const u = new URL(r.request().url());
      if (u.origin !== new URL(base).origin) return r.abort();
      const file = /\/data\/(films)\.json$/.exec(u.pathname) || /\/data\/days\/(.+)\.json$/.exec(u.pathname);
      if (!file) return r.continue();
      const json = file[1] === 'films' ? { schemaVersion: 3, updatedAt: new Date().toISOString(), days, cinemaDays: {}, covered: real.covered, formats: [], specials: [], films }
        : { schemaVersion: 3, day: file[1], urlPrefix: {}, shows: days.indexOf(file[1]) === 1 ? shows : {} };
      return r.fulfill({ json });
    });
    if (place) await context.addInitScript(v => { if (!localStorage.getItem('bioscoopradar_location_v1')) localStorage.setItem('bioscoopradar_location_v1', v); }, JSON.stringify({ location: place, radiusKm: km }));
    const page = await context.newPage();
    page.on('pageerror', e => /Transition was aborted/.test(e.message) || failures.push(`page error at ${width}px: ${e.message}`));
    await page.goto(base + url, { waitUntil: 'networkidle' });
    return page;
  };
  const options = page => page.locator('#radiusSelect option').allTextContents();
  const chip = async page => (await page.locator('#locationChipText').innerText()).trim();
  const inRange = page => page.evaluate(() => [...new Set(cinemas.filter(c => isInRange(c.id)).map(c => c.city))].sort());
  const checker = where => (ok, what, got) => { if (!ok) failures.push(`${where}: ${what}${got === undefined ? '' : ` (got ${JSON.stringify(got)})`}`); };

  const visit = async width => {
    const check = checker(`${width}px`);
    const page = await open(width);
    const main = () => page.locator('main').innerText();
    await page.click('.date-btn >> nth=1');
    await page.click('.view-btn[data-view="theater"]');
    check(/CineLounge/.test(await main()), 'within 15 km Houten is there');
    await page.click('#locationChip');
    check((await options(page))[0] === 'Alleen Utrecht', 'the first choice is the town itself', await options(page));
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'the opened menu fits the screen');
    await page.selectOption('#radiusSelect', 'town');
    check(await chip(page) === 'Alleen Utrecht', 'the button says so', await chip(page));
    check(await page.locator('#radiusSelect').evaluate(s => {   // the chosen text fits: its own width, the padding and the arrow
      const c = document.createElement('canvas').getContext('2d'), css = getComputedStyle(s); c.font = `${css.fontWeight} ${css.fontSize} ${css.fontFamily}`;
      return c.measureText(s.selectedOptions[0].text).width + parseFloat(css.paddingLeft) + parseFloat(css.paddingRight) <= s.clientWidth + 1;
    }) && await page.locator('#gpsBtnLabel').evaluate(l => l.scrollWidth <= l.clientWidth), 'both texts can be read in full');
    check((await inRange(page)).join() === 'Utrecht', 'only cinemas in Utrecht', await inRange(page));
    const text = await main();
    check(/Springhaver/.test(text) && !/CineLounge|Figi/.test(text), 'and only those are listed');
    check(/bioscopen in Utrecht/.test(await page.locator('#locationSummary').textContent()), 'the summary', await page.locator('#locationSummary').textContent());
    check(new URL(page.url()).search === '?plaats=Utrecht&km=alleen', 'the address can be shared', page.url());
    await page.evaluate(() => { state.search = 'zeister'; render(); });
    await page.waitForFunction(() => allDaysLoaded());
    check(/De komende dagen niet in Utrecht\. Verder weg wel:/.test(await main()), 'a film that is on in another town');
    await page.evaluate(() => { state.search = ''; widenRadius(); });
    check(await chip(page) === 'Utrecht · 15 km', 'searching wider goes to 15 km', await chip(page));
    await page.evaluate(() => { state.radiusKm = 'town'; saveLocation(); });
    await page.goto(base + '/', { waitUntil: 'networkidle' });
    check(await chip(page) === 'Alleen Utrecht', 'it is remembered', await chip(page));
    await page.evaluate(() => setUiLang('en'));
    check(await chip(page) === 'Only Utrecht' && (await options(page))[0] === 'Only Utrecht', 'in English', await chip(page));
    // A place without a cinema: no such choice, and back to a distance.
    await page.evaluate(() => setLocation({ label: 'Loenen aan de Vecht', lat: 52.2106, lon: 5.0213, source: 'search' }));
    check(await chip(page) === 'Loenen aan de Vecht · 15 km' && !(await options(page)).some(o => o.startsWith('Only')) && await page.inputValue('#radiusSelect') === '15', 'a place without a cinema', [await chip(page), await options(page)]);
  };
  const places = async () => {
    const check = checker('places');
    const one = async (place, want, chipText) => {
      const page = await open(390, { place, km: 'town' });
      const got = [(await inRange(page)).join(), await chip(page)];
      check(got[0] === want && got[1] === chipText, place.label, got);
    };
    await one({ label: "'s-Hertogenbosch", lat: 51.6978, lon: 5.3037, source: 'search' }, "'s-Hertogenbosch,Den Bosch", "Alleen 's-Hertogenbosch");
    await one({ label: 'Den Bosch', lat: 51.6978, lon: 5.3037, source: 'city' }, "'s-Hertogenbosch,Den Bosch", 'Alleen Den Bosch');
    await one({ label: "'s-Gravenhage", lat: 52.0786, lon: 4.2887, source: 'search' }, 'Den Haag', "Alleen 's-Gravenhage");
    await one({ label: '3511 AB Utrecht', lat: 52.0907, lon: 5.1214, source: 'search' }, 'Utrecht', 'Alleen Utrecht');
    await one({ label: 'Utrecht', lat: 52.0907, lon: 5.1214, source: 'gps' }, 'Utrecht', 'Alleen Utrecht');
    const page = await open(390, { place: { label: 'Utrecht', lat: 51.0, lon: 5.9, source: 'search' }, km: 'town' });   // the same name, far away
    check(await chip(page) === 'Utrecht · 15 km', 'a namesake far away', await chip(page));
  };
  const links = async () => {
    const check = checker('links');
    let page = await open(1100, { url: '/?plaats=Utrecht&km=alleen', place: null });
    check(await chip(page) === 'Alleen Utrecht', 'a shared link', await chip(page));
    page = await open(390, { url: '/?plaats=Utrecht&km=onzin', place: null });
    check(await chip(page) === 'Utrecht · 15 km', 'a wrong distance is ignored', await chip(page));
    page = await open(320, { place: { label: 'Alphen aan den Rijn', lat: 52.129, lon: 4.655, source: 'search' }, km: 'town' });
    await page.click('#locationChip');
    check(await chip(page) === 'Alleen Alphen aan den Rijn', 'a long name', await chip(page));
    check(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'which fits a narrow phone');
    const box = await page.locator('#gpsBtn').boundingBox(), sel = await page.locator('#radiusSelect').boundingBox();
    check(sel.x + sel.width <= 320 && box.x + box.width <= sel.x && box.width >= 60, 'with room for the button beside it', [box, sel]);
    if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT });
  };
  await Promise.all([visit(390), visit(1100), places(), links()]);
  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('town only ok');
})().catch(e => { console.error(e); process.exit(1); });
