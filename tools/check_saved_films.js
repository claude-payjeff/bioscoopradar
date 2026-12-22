// Checks saving films: the buttons, the line above the list and what it says about each film, with a
// made-up programme and a fixed clock.
// Usage: node tools/check_saved_films.js http://localhost:8000 [folder for screenshots]   (tests/test_saved_films.py runs it)
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const shots = process.argv[3];
  const real = JSON.parse(fs.readFileSync(path.join(__dirname, '../data/films.json'), 'utf8'));
  const days = ['2027-01-12', '2027-01-13'];
  const films = {
    near: { title: 'Near film', on: [0, 1] }, later: { title: 'Later film', on: [1] }, far: { title: 'Far film', on: [1] },
    started: { title: 'Started film', on: [0] }, 'new-name': { title: 'Renamed film', on: [1] },
  };
  const shows = {
    [days[0]]: { 'kriterion-amsterdam': [['near', '20:15', 'OV'], ['started', '08:00', 'OV']] },
    [days[1]]: { 'kriterion-amsterdam': [['near', '14:00', 'OV'], ['near', '19:00', 'OV'], ['later', '10:00', 'NL'], ['new-name', '21:00', 'OV']], 'forum-groningen': [['far', '20:00', 'OV']] },
  };
  const failures = [];
  const check = (ok, what) => { if (!ok) failures.push(what); };
  const same = (got, want, what) => check(got === want, `${what}: wanted "${want}", got "${got}"`);
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block', timezoneId: 'Europe/Amsterdam' });
  await context.clock.setFixedTime(new Date(`${days[0]}T12:00:00+01:00`));
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== new URL(base).origin) return route.abort();
    if (url.pathname === '/data/films.json') return route.fulfill({ json: { ...real, days, cinemaDays: {}, films } });
    if (url.pathname === '/data/film_redirects.json') return route.fulfill({ json: { 'old-name': 'new-name' } });
    const m = url.pathname.match(/^\/data\/days\/(.+)\.json$/);
    if (m) return route.fulfill({ json: { schemaVersion: 3, day: m[1], urlPrefix: {}, shows: shows[m[1]] || {} } });
    return route.continue();
  });
  const page = await context.newPage();
  page.on('pageerror', e => failures.push(`page error: ${e.message}`));
  const go = async p => { await page.goto(base + p, { waitUntil: 'networkidle' }); await page.waitForTimeout(700); };
  const stored = () => page.evaluate(() => JSON.parse(localStorage.getItem('bioscoopradar_saved_films_v1') || '[]').map(f => f.id).join(' '));
  const summary = () => page.locator('#savedSummary').innerText();
  const line = id => page.locator(`[data-saved="${id}"] p`).nth(1).innerText();

  await go('/bioscoop/amsterdam/');
  check(!await page.locator('#savedFilms').isVisible(), 'nothing shows until a film is saved');
  const button = page.locator('.timeline-row [data-action="toggleSaved"][data-id="near"]').first();
  const y = (await button.boundingBox()).y;
  await button.click();
  await page.waitForTimeout(200);
  check(Math.abs((await button.boundingBox()).y - y) < 2, 'the list stays in place while saving');
  same(await button.getAttribute('aria-pressed'), 'true', 'the button shows it is saved');
  same(await page.evaluate(() => document.activeElement.dataset.id), 'near', 'the keyboard stays on the button');
  same(await stored(), 'near', 'kept in the browser');
  same(await summary(), 'Bewaarde films (1) · 1 bij jou in de buurt', 'the line above the list');

  // Later visits, with films of every kind.
  await page.evaluate(() => localStorage.setItem('bioscoopradar_saved_films_v1', JSON.stringify(
    [['gone', 'Gone film'], ['far', 'Far film'], ['started', 'Started film'], ['old-name', 'Old name'], ['later', 'Later film'], ['near', 'Near film']].map(([id, title]) => ({ id, title })))));
  await go('/bioscoop/amsterdam/');
  same(await summary(), 'Bewaarde films (6) · 3 bij jou in de buurt', 'how many are near');
  check(!await page.locator('#savedList').isVisible(), 'the list is closed until asked for');
  await page.click('#savedFilms summary');
  if (shots) await page.screenshot({ path: `${shots}/saved.png` });
  same(await page.evaluate(() => [...document.querySelectorAll('[data-saved]')].map(e => e.dataset.saved).join(' ')), 'near later new-name far gone started', 'near and soonest first; a moved film under its new name');
  check(/^Vandaag 20:15 · Kriterion · .* km · nog 2 voorstellingen deze week$/.test(await line('near')), `the next showing: ${await line('near')}`);
  check(/^Morgen 10:00 · Kriterion · .* km$/.test(await line('later')), `tomorrow: ${await line('later')}`);
  check(/^Niet binnen 15 km\. Dichtstbij: Forum Groningen .*Morgen 20:00$/.test(await line('far')), `far away: ${await line('far')}`);
  check(/nergens/.test(await line('gone')) && /nergens/.test(await line('started')), 'a film that is over stays in the list');
  same(await page.locator('[data-saved="gone"] a').count(), 0, 'a film that is gone has no page to link to');
  // Filters don't change what the saved films say.
  await page.evaluate(() => document.querySelector('[data-lang="NL"]').click());
  same(await summary(), 'Bewaarde films (6) · 3 bij jou in de buurt', 'filters leave the saved films alone');
  await page.evaluate(() => document.querySelector('[data-lang="ALL"]').click());
  await page.locator('[data-saved="gone"] button').click();
  same(await stored(), 'far started new-name later near', 'removed from the list');
  check(await page.locator('#savedList').isVisible(), 'the list stays open while removing');

  for (const view of ['movie', 'theater']) {
    await page.evaluate(v => document.querySelector(`.view-btn[data-view="${v}"]`).click(), view);
    await page.waitForTimeout(300);
    same(await page.locator('#contentContainer [data-action="toggleSaved"][data-id="near"]').first().getAttribute('aria-pressed'), 'true', `view "${view}" has the button`);
    if (shots) await page.screenshot({ path: `${shots}/saved-${view}.png` });
  }
  // A film's own page has the button, not the list.
  const fid = Object.keys(real.films).find(id => fs.existsSync(path.join(__dirname, `../film/${id}/index.html`)));
  films[fid] = { title: real.films[fid].title, on: [1] };
  shows[days[1]]['kriterion-amsterdam'].push([fid, '18:00', 'OV']);
  await go(`/film/${fid}/`);
  check(await page.locator('#contentContainer [data-action="toggleSaved"]').first().isVisible(), 'a film page has the button');
  check(!await page.locator('#savedFilms').isVisible(), 'a film page has no list');
  await page.evaluate(() => localStorage.setItem('bioscoopradar_saved_films_v1', '{"broken":'));
  await go('/bioscoop/amsterdam/');
  check(!await page.locator('#savedFilms').isVisible(), 'broken storage is simply empty');

  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('saved films ok');
})().catch(e => { console.error(e); process.exit(1); });
