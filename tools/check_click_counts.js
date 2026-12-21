// Checks that clicks on a cinema's ticket and website links are counted, and only those.
// Usage: node tools/check_click_counts.js http://localhost:8000 /bioscoop/<town>/<cinema>/
// The site is served as https://bioscoopradar.nl from the local server (counting only runs there).
// Every request to GoatCounter is caught here and never sent; every other outside request is blocked,
// so clicking a ticket link opens nothing. tests/test_click_counts.py runs it when Playwright is there.
const { chromium } = require('playwright');

(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const path = process.argv[3] || '/';
  const browser = await chromium.launch();
  const context = await browser.newContext({ serviceWorkers: 'block' });
  await context.addInitScript(() => {
    Object.defineProperty(Navigator.prototype, 'webdriver', { get: () => false });
    // Clicked links open nothing (new tabs could crash the test browser); the site's own listener,
    // further down the same capture path, still sees every click.
    for (const type of ['click', 'auxclick']) window.addEventListener(type, e => e.preventDefault(), true);
  });
  const hits = [];
  await context.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.hostname.endsWith('goatcounter.com')) {
      hits.push(Object.fromEntries(url.searchParams));
      return route.fulfill({ status: 204, body: '' });
    }
    if (url.hostname === 'bioscoopradar.nl') {
      const r = await fetch(base + url.pathname + url.search);
      return route.fulfill({ status: r.status, headers: { 'content-type': r.headers.get('content-type') || '' },
                             body: Buffer.from(await r.arrayBuffer()) });
    }
    return route.abort();
  });
  const failures = [];
  const check = (ok, what) => { if (!ok) failures.push(what); };
  // Waits until `n` requests have reached GoatCounter (or 5 s): a slow machine must not fail the check.
  const events = () => hits.filter(h => h.e === 'true');
  const settle = async (n, of = () => hits) => { for (let t = 0; t < 50 && of().length < n; t++) await new Promise(r => setTimeout(r, 100)); };
  const page = await context.newPage();
  page.on('dialog', d => d.dismiss());

  await page.goto('https://bioscoopradar.nl' + path, { waitUntil: 'networkidle' });
  await settle(1);
  const views = hits.filter(h => !h.e);
  check(views.length === 1 && views[0].p === path, `one page view for ${path}, got ${JSON.stringify(views)}`);

  const first = page.locator('a[data-go^="kaartjes/"]').first();
  check(await first.count() === 1, 'a ticket link marked with data-go');
  const name = await first.getAttribute('data-go');
  // The page may draw its lists again (data arriving): always find the link afresh by its name.
  const ticket = page.locator(`a[data-go="${name}"]`).first();
  hits.length = 0;
  await ticket.click({ noWaitAfter: true });
  await settle(1, events);
  const clicks = events();
  check(clicks.length === 1 && clicks[0].p === name, `one event "${name}", got ${JSON.stringify(hits)}`);
  check(clicks.length === 1 && / · /.test(clicks[0].t || ''), `event titled "film · cinema", got ${JSON.stringify(clicks[0])}`);
  check(clicks.length === 1 && !clicks[0].r && !clicks[0].s, 'no referrer or screen size with an event');

  hits.length = 0;
  await ticket.click({ button: 'middle', noWaitAfter: true });
  await settle(1, events);
  check(events().length === 1 && events()[0].p === name, `a middle click counts too, got ${JSON.stringify(hits)}`);

  hits.length = 0;
  await page.evaluate(() => {   // a link without data-go, like our own links (a real one would leave the page)
    const a = document.createElement('a');
    a.href = '#';
    a.textContent = 'x';
    document.body.append(a);
    a.click();
    a.remove();
  });
  await page.waitForTimeout(500);   // nothing should arrive
  check(!hits.some(h => h.e === 'true'), `no event for a link to our own pages, got ${JSON.stringify(hits)}`);

  hits.length = 0;
  await page.evaluate(() => localStorage.setItem('skipgc', 't'));
  await ticket.click({ noWaitAfter: true });
  await page.waitForTimeout(500);   // nothing should arrive
  check(events().length === 0, `nothing counted in a browser the owner switched off, got ${JSON.stringify(hits)}`);

  await browser.close();
  failures.forEach(f => console.log('FAIL ' + f));
  console.log(failures.length ? `${failures.length} check(s) failed` : 'clicks counted as expected');
  process.exit(failures.length ? 1 : 0);
})();
