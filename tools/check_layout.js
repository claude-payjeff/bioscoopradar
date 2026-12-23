// Checks the controls above the list: three rows on computers, the menus, and the same controls in the sheet on phones.
// Usage: node tools/check_layout.js http://localhost:8000   (tests/test_layout.py runs it)
const { chromium } = require('playwright');
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const browser = await chromium.launch();
  const failures = [];
  const check = (ok, what) => { if (!ok) failures.push(what); };
  const open = async (width, height) => {
    const context = await browser.newContext({ viewport: { width, height }, serviceWorkers: 'block' });
    await context.route('**/*', route => new URL(route.request().url()).origin === new URL(base).origin ? route.continue() : route.abort());
    const page = await context.newPage();
    page.on('pageerror', e => failures.push(`page error at ${width}px: ${e.message}`));
    await page.goto(`${base}/bioscoop/weesp/`, { waitUntil: 'networkidle' });
    return page;
  };
  const seen = (page, sel) => page.locator(sel).first().isVisible();
  const top = page => page.evaluate(() => Math.round(document.querySelector('main').getBoundingClientRect().top + scrollY));

  const wide = async () => {
    const page = await open(1280, 800);
    for (const view of ['now', 'movie', 'theater']) {
      await page.click(`.view-btn[data-view="${view}"]`);
      for (const width of [1024, 1280, 1920]) {
        await page.setViewportSize({ width, height: 800 });
        const h = await top(page);
        check(h <= 205, `three rows in view "${view}" at ${width}px (${h}px high)`);
      }
      check(await seen(page, '#sortSelect') === (view === 'movie'), `sorting shows only by film (view "${view}")`);
    }
    await page.setViewportSize({ width: 1280, height: 800 });
    for (const sel of ['#locationInput', '.lang-btn', '#favToggle', '#genreChips', '#formatSelect', '#kidsAges']) check(!await seen(page, sel), `${sel} is out of sight until asked for`);

    await page.click('#filtersBtn');
    check(await seen(page, '.lang-btn') && await seen(page, '.part-btn') && await seen(page, '#formatSelect') && await seen(page, '#genreChips') && !await seen(page, '#genreToggle'), 'Filters opens genre, language, time of day and format');
    check(await page.evaluate(() => document.activeElement.classList.contains('genre-chip')), 'and the keyboard goes to its first choice');
    const chips = () => page.locator('#activeFilterText button').allInnerTexts();
    const place = () => page.locator('.genre-chip').evaluateAll(l => l.map(b => { const r = b.getBoundingClientRect(); return [r.x, r.y, r.width].map(Math.round).join(); }).join(' '));
    const only = kinds => page.evaluate(k => { const l = getFilteredMovies(); return l.length > 0 && l.length < movies.length && l.every(m => m.kinds.some(x => k.includes(x))) ? l.length : 0; }, kinds);
    const before = await place();
    await page.click('[data-genre="comedy"]');
    const one = await only(['comedy']);
    await page.click('[data-genre="thriller"]');
    check(one && await only(['comedy', 'thriller']) > one, 'a second genre adds its films');
    check(await place() === before, 'choosing genres moves none of the chips');
    check(await seen(page, '#genreChips') && await page.locator('.genre-chip[aria-pressed="true"]').count() === 2, 'the menu stays open and both are marked');
    check((await chips()).join() === 'Komedie,Thriller & misdaad' && await page.locator('#filterCount').innerText() === '1', 'each genre is a chip, and they count as one filter');
    await page.evaluate(() => removeFilter('genre:comedy'));
    check((await chips()).join() === 'Thriller & misdaad', 'its cross takes away one genre');
    await page.evaluate(() => toggleGenre('thriller'));
    check(await page.evaluate(() => !filtersOn()), 'pressing a chosen genre again takes it away');
    await page.click('[data-lang="NL"]');
    check(await seen(page, '.lang-btn'), 'the menu stays open while filters are picked');
    check(await page.locator('#filterCount').innerText() === '1', 'the Filters button counts');
    check(await page.locator('#activeFilterText').innerText() === 'Nederlands gesproken', 'the filter shows as a chip');
    await page.click('#myCinemasBtn');
    check(!await seen(page, '.lang-btn') && await seen(page, '#favToggle'), 'one menu at a time');
    await page.click('#cinemasPop [data-pass="cineville"]');
    check(await page.locator('#filterCount').innerText() === '1', 'a film pass is not counted under Filters');
    await page.keyboard.press('Escape');
    check(!await seen(page, '#favToggle') && await page.evaluate(() => document.activeElement.id) === 'myCinemasBtn', 'Escape closes the menu and goes back to its button');
    await page.click('#myCinemasBtn');
    await page.click('#cinemasBtn');
    check(await seen(page, '#theaterModal') && !await seen(page, '#favToggle'), 'choosing cinemas opens the dialog and closes the menu');
    await page.keyboard.press('Escape');

    await page.click('#locationChip');
    check(await seen(page, '#locationInput') && await page.evaluate(() => document.activeElement.id) === 'locationInput', 'the place button opens the place controls');
    await page.selectOption('#radiusSelect', '25');
    check(await page.locator('#locationChipText').innerText() === 'Weesp · 25 km', 'the distance shows on the place button');
    await page.mouse.click(700, 780);
    check(!await seen(page, '#locationInput'), 'a click elsewhere closes the place controls');
    await page.click('#kidsToggle');
    check(await seen(page, '#agesWide #kidsAges'), 'the ages show under Kinderfilms');

    // A window made narrow (or a phone turned upright) gets the sheet, and back.
    await page.setViewportSize({ width: 390, height: 844 });
    check(!await seen(page, '#kidsToggle') && await page.locator('#filterCount').innerText() === '3', 'phones: everything behind Filters, all counted');
    await page.click('#filtersBtn');
    for (const sel of ['#kidsToggle', '#kidsGroup #kidsAges', '#favToggle', '#cinemasBtn', '#genreToggle', '.lang-btn', '.part-btn', '#formatSelect']) check(await seen(page, sel), `phones: ${sel} is in the sheet`);
    for (const sel of ['#myCinemasBtn', '.menu-foot', '#cinemasPop [data-pass]', '.menu-label']) check(!await seen(page, sel), `phones: ${sel} is not`);
  };

  const phone = async () => {
    const page = await open(390, 844);
    const order = await page.evaluate(() => ['dateSelector', 'locationChip', 'filtersBtn'].map(id => document.getElementById(id).getBoundingClientRect().top));
    check(order[0] < order[1] && order[1] < order[2], 'phones: days, place, then filters');
    check(await seen(page, '#searchToggle') && !await seen(page, '#searchInput'), 'phones: a search button stands in for the search field');
    await page.click('#searchToggle');
    check(await seen(page, '#searchInput'), 'phones: and opens it');
    await page.click('#searchToggle');
    check(await top(page) <= 220, `phones: the bars stay low (${await top(page)}px)`);
    await page.click('.view-btn[data-view="movie"]');
    await page.click('#filtersBtn');
    check(await seen(page, '#sortNarrow #sortSelect'), 'phones: sorting is in the sheet, by film');
    check(!await seen(page, '#genreChips'), 'phones: genres start folded');
    await page.click('#genreToggle');
    await page.click('[data-genre="comedy"]');
    await page.click('[data-genre="romance"]');
    check(await page.locator('#genreSummary').innerText() === 'Komedie, Romantiek', 'phones: the chosen genres show on the button');
    await page.click('#genreToggle');
    check(!await seen(page, '#genreChips') && await page.locator('#genreToggle').getAttribute('aria-expanded') === 'false', 'phones: and it folds again');
    await page.evaluate(() => { state.genres = []; render(); });
    await page.click('.sheet-foot .show-results');
    check(!await seen(page, '.lang-btn'), 'phones: the button closes the sheet');
    await page.click('#locationChip');
    check(await seen(page, '#locationInput'), 'phones: the place controls open below the button');
  };

  // A+ makes everything larger, also on the next page, and nothing falls off the screen. And every view says that a time leads to tickets.
  const large = async (width, height) => {
    const page = await open(width, height);
    const size = () => page.evaluate(() => parseFloat(getComputedStyle(document.querySelector('main .text-xs, #contentContainer .text-xs')).fontSize));
    const before = await size();
    check(before >= 13, `small text is at least 13 px (${before})`);
    await page.click('#textSizeBtn');
    check(await size() > before * 1.15 && await page.locator('#textSizeBtn').innerText() === 'A−', `A+ makes the text larger at ${width}px and turns into A−`);
    await page.reload({ waitUntil: 'networkidle' });
    check(await size() > before * 1.15, 'the choice is remembered');
    await page.locator('.date-btn').nth(1).click();
    for (const view of ['now', 'movie', 'theater']) {
      await page.click(`.view-btn[data-view="${view}"]`);
      // The views change with a transition: wait for the new one.
      const told = await page.waitForFunction(v => (v === 'now' ? document.querySelector('.timeline-row') : document.querySelector(v === 'movie' ? '[data-film-card] .pick-time' : '.theater-head + div .pick-time'))
        && document.getElementById('contentContainer').innerText.includes(v === 'now' ? 'Kaartjes' : 'Kies een tijd voor kaartjes'), view, { timeout: 5000 }).catch(() => null);
      check(told, `view "${view}" at ${width}px says where a time leads`);
      const over = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth);
      check(over <= 0, `large text at ${width}px, view "${view}": ${over}px too wide`);
    }
    check(await page.evaluate(() => { const box = document.getElementById('dateSelector').getBoundingClientRect(); return [...document.querySelectorAll('.date-btn')].every(b => b.getBoundingClientRect().right <= box.right); }), `all days are in sight at ${width}px`);
    await page.click('#textSizeBtn');
    check(await size() === before && await page.evaluate(() => localStorage.getItem('bioscoopradar_text_v1')) === null, 'A− goes back, and nothing stays behind');
  };

  await Promise.all([wide(), phone(), large(360, 740), large(390, 844), large(1024, 768)]);
  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('layout ok');
})().catch(e => { console.error(e); process.exit(1); });
