// Checks the search field: films and cinemas while typing, small typing errors, and where and when a film
// is on when today has nothing. With made-up films, so it doesn't depend on what is playing.
// Usage: node tools/check_search.js http://localhost:8000   (tests/test_search.py runs it)
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const real = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'data', 'films.json')));
  const failures = [];
  const browser = await chromium.launch();
  const day = n => { const d = new Date(); d.setHours(12, 0, 0, 0); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
  const shows = {
    1: { 'springhaver-utrecht': [['spider', '20:00', 'OV', 'https://t.example/1']] },
    2: { 'lido-leiden': [['verweg', '19:00', 'OV', 'https://t.example/2']] },
    3: { 'springhaver-utrecht': [['amelie', '13:45', 'OV', 'https://t.example/3']] },
    4: { 'slachtstraat-utrecht': [['amelie', '21:00', 'OV', 'https://t.example/4']] },
  };
  const films = {
    amelie: { title: 'Amélie', genres: ['Romance'], on: [3, 4] }, spider: { title: 'Spider-Man', genres: ['Action'], on: [1] },
    verweg: { title: 'Verweg', on: [2] },
  };
  const days = [0, 1, 2, 3, 4, 5, 6].map(day);
  const open = async (width, { url = '/', mock = true } = {}) => {
    const context = await browser.newContext({ viewport: { width, height: 800 }, serviceWorkers: 'block' });
    await context.route('**/*', r => {
      const u = new URL(r.request().url());
      if (u.origin !== new URL(base).origin) return r.abort();
      const file = mock && (/\/data\/(films)\.json$/.exec(u.pathname) || /\/data\/days\/(.+)\.json$/.exec(u.pathname));
      if (!file) return r.continue();
      const json = file[1] === 'films' ? { schemaVersion: 3, updatedAt: new Date().toISOString(), days, cinemaDays: {}, covered: real.covered, formats: [], specials: [], films }
        : { schemaVersion: 3, day: file[1], urlPrefix: {}, shows: shows[days.indexOf(file[1])] || {} };
      return r.fulfill({ json });
    });
    await context.addInitScript(() => localStorage.setItem('bioscoopradar_location_v1', JSON.stringify({ location: { label: 'Utrecht', lat: 52.0907, lon: 5.1214, source: 'city' }, radiusKm: 15 })));
    const page = await context.newPage();
    // Leaving for another page cuts a running transition short; the browser reports that as an error.
    page.on('pageerror', e => /Transition was aborted/.test(e.message) || failures.push(`page error at ${width}px: ${e.message}`));
    await page.goto(base + url, { waitUntil: 'networkidle' });
    return page;
  };
  const visit = async width => {
    const page = await open(width);
    const check = (ok, what, got) => { if (!ok) failures.push(`${width}px: ${what}${got === undefined ? '' : ` (got ${JSON.stringify(got)})`}`); };
    const input = page.locator('#searchInput'), list = page.locator('#searchSuggestions');
    const type = async text => {
      if (!await input.isVisible()) await page.click('#searchToggle');
      await input.fill('');
      await input.pressSequentially(text);
      await page.waitForFunction(() => allDaysLoaded());
      return await list.isVisible() ? (await list.locator('li').allInnerTexts()).map(x => x.replace(/\s+/g, ' ').trim()) : [];
    };
    const results = () => page.locator('main').innerText();

    let got = await type('amelie');
    check(got.length === 1 && /Amélie .*13:45 · Springhaver$/.test(got[0]), 'a film without its accent, with its next showing nearby', got);
    check(await list.locator('a').first().getAttribute('href').then(h => h.endsWith('film/amelie/')), 'which opens its page');
    await page.keyboard.press('ArrowDown');
    check(await input.getAttribute('aria-activedescendant') === 'search-sugg-0' && await list.locator('[aria-selected="true"]').count() === 1, 'the arrow keys choose');
    await page.keyboard.press('Escape');
    check(!await list.isVisible() && await input.inputValue() === 'amelie', 'Escape closes the list and keeps the text');
    const text = await results();
    check(/Vandaag niets meer, wel op deze dagen/.test(text) && text.includes('13:45') && text.includes('21:00') && /Alle dagen en bioscopen voor Amélie/.test(text), 'nothing today: the other days, with a link to all of them', text.slice(0, 300));

    check((await type('amelei')).length === 1, 'a small typing error');
    check((await type('spiderman')).length === 1, 'words written as one');
    check(!(await type('el')).some(x => /Amélie/.test(x)), 'two letters only find the start of a word');
    got = await type('verweg');
    check(/Niet binnen 15 km, wel in Leiden/.test(got[0]), 'a film that is only on further away', got);
    await page.keyboard.press('Enter');
    check(!await list.isVisible() && /Verder weg wel:/.test(await results()), 'Enter closes the list, and the page says where');
    check((await type('romantiek')).length === 0 && /Amélie/.test(await results()), 'a genre still filters');
    check((await type('xyzzyq')).length === 0 && /Niets gevonden voor “xyzzyq”/.test(await results()), 'nothing found says so');
    got = await type('springh');
    check(got.length === 1 && /^Springhaver Bioscoop · Utrecht/.test(got[0]), 'a cinema', got);
    if (width === 390) {
      const missing = await page.evaluate(async () => {
        const pages = cinemas.filter(c => cinemasWithData.has(c.id)).map(cinemaPageHref);
        const found = await Promise.all(pages.map(p => fetch(p, { method: 'HEAD' }).then(r => r.ok)));
        return pages.filter((p, i) => !found[i]);
      });
      check(!missing.length, 'every cinema suggested has its page', missing);
    }
    await list.locator('a').first().click();
    await page.waitForURL('**/bioscoop/utrecht/springhaver-utrecht/');
  };
  const filmPage = async () => {
    const fid = Object.keys(real.films)[0];
    const page = await open(1100, { url: `/film/${fid}/`, mock: false });
    const before = await page.locator('#contentContainer').innerText();
    await page.locator('#searchInput').pressSequentially('zz');
    if (await page.locator('#contentContainer').innerText() !== before || await page.locator('#activeFilterText button').count()) failures.push('a film page keeps its own film while typing');
  };
  await Promise.all([visit(390), visit(1100), filmPage()]);
  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('search ok');
})().catch(e => { console.error(e); process.exit(1); });
