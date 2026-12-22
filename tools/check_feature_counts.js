// Checks that using a feature is counted once per page, says nothing about which film or cinema, and
// that undoing, cancelling and browsers the owner switched off are not counted.
// Usage: node tools/check_feature_counts.js http://localhost:8000   (tests/test_click_counts.py runs it)
// Served as https://bioscoopradar.nl from the local server; every GoatCounter request is caught, never sent.
const { chromium } = require('playwright');
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const browser = await chromium.launch();
  const failures = [];
  // A film that is on now: titles come and go.
  const { films } = await (await fetch(`${base}/data/films.json`)).json();
  const [FILM] = Object.entries(films).find(([, f]) => f.on.length > 5 && !/[<>&]/.test(f.title));

  async function visit(name, path, { init = () => {}, stored = {} } = {}, steps) {
    const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: 1280, height: 900 }, acceptDownloads: true });
    await context.addInitScript(() => Object.defineProperty(Navigator.prototype, 'webdriver', { get: () => false }));
    await context.addInitScript(s => { for (const [k, v] of Object.entries(s)) localStorage.setItem(k, v); }, stored);
    await context.addInitScript(init);
    const hits = [];
    await context.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.hostname.endsWith('goatcounter.com')) { hits.push(Object.fromEntries(url.searchParams)); return route.fulfill({ status: 204, body: '' }); }
      if (url.hostname !== 'bioscoopradar.nl') return route.abort();
      const r = await fetch(base + url.pathname + url.search);
      return route.fulfill({ status: r.status, headers: { 'content-type': r.headers.get('content-type') || '' }, body: Buffer.from(await r.arrayBuffer()) });
    });
    const page = await context.newPage();
    // The test leaves a page while Chromium is still fading it in: that message is not ours.
    page.on('pageerror', e => { if (!/ViewTransition|Transition was/.test(e.message)) failures.push(`${name}: page error: ${e.message}`); });
    page.on('dialog', d => d.dismiss());
    await page.goto('https://bioscoopradar.nl' + path, { waitUntil: 'networkidle' });
    const uses = async () => { await page.waitForTimeout(400); return hits.filter(h => h.e === 'true').map(h => h.p); };
    const expect = async (list, what) => {
      const got = await uses();
      if (got.join() !== list.map(x => `gebruik/${x}`).join()) failures.push(`${name}: ${what}: expected ${list}, got ${JSON.stringify(got)}`);
      hits.length = 0;
    };
    const click = selector => page.evaluate(s => document.querySelector(s).click(), selector);
    await steps({ page, expect, click, hits });
    for (const h of hits.filter(x => x.e === 'true')) if (h.r || h.s || h.q) failures.push(`${name}: more than needed: ${JSON.stringify(h)}`);
    await context.close();
  }
  const sharing = () => { Object.defineProperty(Navigator.prototype, 'share', { configurable: true, value: async () => { if (window.cancelShare) throw new DOMException('no', 'AbortError'); } }); };
  const film = `/film/${FILM}/`;

  await Promise.all([
    visit('features', '/', { init: sharing }, async ({ page, expect, click, hits }) => {
      await page.locator('[data-date]').nth(1).click();   // tomorrow: a full day at any hour
      await expect([], 'just looking');
      await click('#contentContainer [data-action="toggleSaved"]');
      await page.waitForTimeout(300);
      const seen = JSON.stringify(hits);
      const id = await page.evaluate(() => JSON.parse(localStorage.getItem('bioscoopradar_saved_films_v1'))[0].id);
      if (seen.includes(id)) failures.push(`the saved film is in the count: ${seen}`);
      await expect(['film-bewaard'], 'a film saved');
      await click('#contentContainer [data-action="toggleSaved"]');
      await click('#contentContainer [data-action="toggleSaved"]');
      await expect([], 'taken off, and once per page');
      await click('.view-btn[data-view="theater"]');
      await page.waitForTimeout(300);
      await click('#contentContainer [data-action="toggleFavorite"]');
      await expect(['favoriet'], 'a cinema starred');
      await click('#contentContainer [data-action="openShowing"]');
      await page.evaluate(() => { window.cancelShare = true; });
      await click('#showingModal [data-action="shareShowing"]');
      await expect([], 'sharing cancelled');
      await page.evaluate(() => { window.cancelShare = false; });
      await click('#showingModal [data-action="shareShowing"]');
      await expect(['delen'], 'shared');
      await click('#showingModal [data-action="calendarShowing"]');
      await expect(['agenda'], 'in the calendar');
      await click('footer [data-action="openTransfer"]');
      await expect(['overzetten'], 'transfer opened');
    }),
    visit('transfer arrives', '/#overzetten=1_f.kriterion-amsterdam', {}, async ({ page, expect, hits }) => {
      await page.locator('#transferDialog [data-add]').click();
      await page.waitForTimeout(300);
      if (JSON.stringify(hits).includes('kriterion')) failures.push('settings in the count');
      await expect(['overgezet'], 'added');
    }),
    visit('shared link', `${film}?bioscoop=kriterion-amsterdam&dag=2026-12-23&tijd=20:30`, {}, async ({ expect }) => { await expect(['gedeelde-link'], 'opened'); }),
    visit('home screen', '/', { init: () => { Object.defineProperty(Navigator.prototype, 'standalone', { get: () => true }); } }, async ({ page, expect }) => {
      await expect(['beginscherm'], 'started from the icon');
      await page.evaluate(() => { location.href = '/bioscoop/utrecht/'; });
      await page.waitForURL('**/utrecht/');
      await page.waitForLoadState('networkidle');
      await expect([], 'the next page is not another start');
    }),
    visit('switch on the privacy page', '/#toggle-goatcounter', {}, async ({ page, expect, click, hits }) => {
      if (hits.length) failures.push(`the visit that turns counting off was counted: ${JSON.stringify(hits)}`);
      if (await page.evaluate(() => localStorage.getItem('skipgc')) !== 't') failures.push('counting not turned off');
      if (page.url().includes('#')) failures.push('the switch stays in the address');
      await click('footer [data-action="openTransfer"]');
      await expect([], 'turned off');
    }),
    visit('owner', film + '?bioscoop=kriterion-amsterdam&dag=2026-12-23&tijd=20:30', { stored: { skipgc: 't' } }, async ({ expect, click }) => {
      await click('#contentContainer [data-action="toggleSaved"]');
      await expect([], 'switched off');
    }),
  ]);
  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('features counted as expected');
})().catch(e => { console.error(e); process.exit(1); });
