// Checks that starred cinemas open the home page: also outside the chosen distance, and without a place
// (no start card then), while new visitors, town pages and searching stay as they were.
// Usage: node tools/check_favorites_start.js http://localhost:8000 [folder for screenshots]
// (tests/test_favorites_start.py runs it)
const { chromium } = require('playwright');
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const shots = process.argv[3];
  const failures = [];
  const browser = await chromium.launch();
  const UTRECHT = { label: 'Utrecht', lat: 52.0907, lon: 5.1214, source: 'city' };
  const FAV = 'kriterion-amsterdam';

  async function visit(name, { favs = [FAV], place = null, view = '', path = '/', width = 390 }, steps) {
    const context = await browser.newContext({ viewport: { width, height: 844 }, serviceWorkers: 'block' });
    await context.route('**/*', r => new URL(r.request().url()).origin === new URL(base).origin ? r.continue() : r.abort());
    await context.addInitScript(([favs, place, view]) => {
      if (sessionStorage.getItem('set')) return;   // a reload keeps what the page stored itself
      sessionStorage.setItem('set', '1');
      if (favs.length) localStorage.setItem('bioscoopradar_favorites_v1', JSON.stringify(favs));
      if (place) localStorage.setItem('bioscoopradar_location_v1', JSON.stringify({ location: place, radiusKm: 15 }));
      if (view) localStorage.setItem('bioscoopradar_view_v1', view);
    }, [favs, place, view]);
    const page = await context.newPage();
    page.on('pageerror', e => failures.push(`${name}: page error: ${e.message}`));
    await page.goto(base + path, { waitUntil: 'networkidle' });
    await page.locator('[data-date]').nth(1).click();   // tomorrow: a full day at any hour
    await page.waitForTimeout(400);
    const look = () => page.evaluate(() => ({
      card: !document.getElementById('setLocationHint').classList.contains('hidden'),
      heads: [...document.querySelectorAll('#contentContainer > h2, #contentContainer > h3')].map(e => e.textContent.trim()),
      results: [...document.querySelectorAll('#contentContainer > article, #contentContainer > [data-result]')].map(e => e.innerText),
      chip: document.getElementById('locationChip').classList.contains('hidden') ? '' : document.getElementById('locationChipText').textContent,
      wide: document.documentElement.scrollWidth > innerWidth,
    }));
    const check = (ok, what, got) => { if (!ok) failures.push(`${name}: ${what}${got === undefined ? '' : ` (got ${JSON.stringify(got)})`}`); };
    if (shots) await page.screenshot({ path: `${shots}/start-${name}.png` });
    const seen = await look();
    check(!seen.wide, 'nothing sticks out sideways');
    await steps(seen, { page, look, check });
    await context.close();
  }

  await Promise.all([
    visit('far-now', { place: UTRECHT }, async (s, { check }) => {
      check(s.heads.includes('Jouw bioscopen') && s.heads.includes('Ook in de buurt'), 'both parts', s.heads);
      check(/Kriterion/.test(s.results[0]), 'the far favourite first', s.results[0]);
      check(s.results.some(r => /Utrecht/.test(r)), 'and cinemas nearby');
    }),
    visit('far-theater', { place: UTRECHT, view: 'theater' }, async (s, { check }) => {
      check(/Kriterion/.test(s.results[0]) && s.heads[0] === 'Jouw bioscopen', 'the far favourite first', s.heads);
    }),
    visit('no-place', {}, async (s, { page, look, check }) => {
      check(!s.card, 'no start card');
      check(/Kies je plaats/.test(s.chip), 'a line to choose a place', s.chip);
      check(s.heads.includes('Jouw bioscopen') && s.results.length > 0 && s.results.every(r => /Kriterion/.test(r)), 'only the starred cinema', s.heads);
      // Searching looks in the whole country.
      await page.evaluate(() => { const i = document.getElementById('searchInput'); i.value = 'pathé'; i.dispatchEvent(new Event('input')); });
      await page.waitForTimeout(300);
      const found = await look();
      check(found.results.some(r => !/Kriterion/.test(r)), 'a search finds other cinemas', found.results.length);
      await page.evaluate(() => { const i = document.getElementById('searchInput'); i.value = ''; i.dispatchEvent(new Event('input')); });
      // The line opens the controls; a place brings the cinemas nearby; clearing it goes back.
      await page.locator('#locationChip').click();
      check(await page.locator('#locationInput').isVisible(), 'the line opens the place controls');
      await page.evaluate(() => document.querySelector('.city-btn[data-city="Utrecht"]').click());
      await page.waitForTimeout(300);
      check((await look()).results.some(r => /Utrecht/.test(r)), 'with a place: cinemas nearby too');
      await page.locator('#locationChip').click();
      await page.locator('#clearLocationBtn').click();
      await page.waitForTimeout(300);
      check(!(await look()).card && await page.locator('#locationInput').isVisible(), 'place cleared: own cinemas, and the field ready to type in');
      // Without the last star the start card is back.
      await page.evaluate(() => document.querySelector('[data-action="clearAllTheaters"]').click());
      await page.waitForTimeout(300);
      check((await look()).card, 'no stars left: the start card');
    }),
    // A starred cinema with nothing on that day: the page says why the list is empty and how to go on.
    visit('own-chip', { width: 1000 }, async (s, { page, look, check }) => {
      const chip = page.locator('#activeFilterText [data-id="own"]');
      check(/Alleen Kriterion/.test(await chip.innerText()), 'a chip says it is only the starred cinema');
      check(!(await page.locator('#activeFilterNotice [data-action="resetAllFilters"]').isVisible()), 'no "clear filters" beside it');
      const [empty, next] = await page.evaluate(fav => {   // the first day without, and a later one with
        const i = scheduleDays.indexOf(state.date), own = Object.keys(cinemaDays).find(r => cinemaIdFor(r) === fav);
        cinemaDays[own] = [i + 2];
        for (const m of movies) m.showtimes = m.showtimes.filter(x => x.cinemaId !== fav || x.day !== state.date);
        render();
        return [document.getElementById('emptyState').innerText, DATE_OPTIONS.find(o => o.iso === scheduleDays[i + 2])];
      }, FAV).catch(e => [String(e), {}]);
      check(/Geen voorstellingen bij Kriterion/.test(empty) && /nog geen plaats gekozen/.test(empty), 'the empty list explains itself', empty);
      check(next.fullLabel && empty.includes(`Naar ${next.fullLabel}`), 'and names the next day', empty);
      if (shots) await page.screenshot({ path: `${shots}/start-own-empty.png` });
      await page.locator('#nextOwnDayBtn').click();
      check(await page.evaluate(() => state.date) === next.iso, 'the button goes there');
      await chip.click();
      await page.waitForTimeout(400);
      check((await look()).results.some(r => !/Kriterion/.test(r)) && !(await chip.count()), 'the cross brings all films');
    }),
    visit('by-time-asks', { favs: [], width: 1000 }, async (s, { page, look, check }) => {
      check(s.card && !(await page.locator('#byTimeNeedsPlace').isVisible()), 'nothing asked yet');
      await page.locator('.view-btn[data-view="now"]').click();
      check(await page.locator('#byTimeNeedsPlace').isVisible(), '"Op tijd" asks for a place');
      check(await page.evaluate(() => document.activeElement.id) === 'locationInput', 'and is ready to type one');
      if (shots) await page.screenshot({ path: `${shots}/start-asks.png` });
      await page.locator('.city-btn[data-city="Utrecht"]').click();
      await page.waitForTimeout(400);
      check(await page.evaluate(() => effectiveView()) === 'now' && (await look()).results.length > 0, 'then shows the list by time');
    }),
    visit('no-place-wide', { width: 1280 }, async (s, { check }) => {
      check(!s.card && s.results.length > 0 && s.results.every(r => /Kriterion/.test(r)), 'own cinemas on a computer');
    }),
    visit('no-place-movie', { view: 'movie' }, async (s, { check }) => {
      check(!s.card && s.heads[0] === 'In jouw bioscopen' && /Kriterion/.test(s.results[0]), 'films in own cinemas first', s.heads);
    }),
    visit('no-place-theater', { view: 'theater' }, async (s, { check }) => {
      check(!s.card && s.heads.join() === 'Jouw bioscopen,Andere bioscopen', 'no "nearby" without a place', s.heads);
    }),
    visit('new-visitor', { favs: [] }, async (s, { page, look, check }) => {
      check(s.card && !s.chip, 'the start card as before');
      await page.evaluate(() => document.querySelector('#contentContainer [data-action="toggleFavorite"]')?.click());
      await page.waitForTimeout(300);
      check((await look()).card, 'the first star does not turn the page upside down');
    }),
    visit('gone-cinema', { favs: ['no-longer-there'] }, async (s, { check }) => {
      check(s.card, 'a star for a cinema that is gone: the start card');
    }),
    visit('town', { path: '/bioscoop/utrecht/' }, async (s, { check }) => {
      check(s.results.length > 0 && !s.results.some(r => /Kriterion/.test(r)), 'a town page stays about its town');
    }),
  ]);
  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('favourites open the home page');
})().catch(e => { console.error(e); process.exit(1); });
