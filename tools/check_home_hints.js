// Checks the small hints: the star tip comes after the first results (and leaves when dismissed),
// the pass filter says how many cinemas it hides, and the start card says what the site stands for.
// Usage: node tools/check_home_hints.js http://localhost:8000   (tests/test_home_hints.py runs it)
const { chromium } = require('playwright');
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const shots = process.argv[3];
  const failures = [];
  const check = (ok, what) => { if (!ok) failures.push(what); };
  const browser = await chromium.launch();
  const context = await browser.newContext({ viewport: { width: 390, height: 664 }, serviceWorkers: 'block' });
  await context.route('**/*', r => new URL(r.request().url()).origin === new URL(base).origin ? r.continue() : r.abort());
  const page = await context.newPage();
  page.on('pageerror', e => failures.push(`page error: ${e.message}`));
  const shot = async n => { if (shots) await page.screenshot({ path: `${shots}/${n}.png` }); };

  await page.goto(base + '/', { waitUntil: 'networkidle' });
  check(/Ook filmhuizen/.test(await page.locator('#setLocationHint').innerText()), 'the promise line on the start card');
  await shot('hint-home');

  await page.goto(base + '/bioscoop/amsterdam/', { waitUntil: 'networkidle' });
  await page.locator('[data-date]:not([data-tonight])').nth(1).click();   // tomorrow: a full day at any hour
  await page.waitForTimeout(500);
  const tip = page.locator('#favTip');
  const before = () => page.evaluate(() => { let n = 0; for (let e = document.getElementById('favTip'); e; e = e.previousElementSibling) if (e.matches('article, [data-result]')) n++; return n; });
  await shot('hint-town');
  for (const [view, n] of [['now', 3], ['movie', 1], ['theater', 1]]) {
    await page.locator(`.view-btn[data-view="${view}"]`).click();
    await page.waitForTimeout(400);
    const got = await tip.isVisible() ? await before() : -1;
    check(got === n, `${view}: the tip after ${n} result(s), got ${got}`);
  }
  await page.locator('.ui-lang-btn[data-ui-lang="en"]').click();
  check(/Star the cinemas/.test(await tip.innerText()), 'the tip in English');
  await page.locator('.ui-lang-btn[data-ui-lang="nl"]').click();

  // The count must equal the difference between the lists without and with the pass.
  const count = async () => Number((await page.locator('#resultSummary').textContent()).match(/\d+/)[0]);
  const all = await count();
  check(!await page.locator('#hiddenCinemas').isVisible(), 'nothing said without a filter');
  await page.evaluate(() => document.querySelector('.pass-btn[data-pass="cineville"]').click());
  await page.waitForTimeout(400);
  const hidden = await page.locator('#hiddenCinemas').innerText();
  check(parseInt(hidden, 10) === all - await count() && /verborgen/.test(hidden), `hidden: "${hidden}", ${all} without, ${await count()} with the pass`);
  await page.evaluate(() => scrollTo(0, 0));
  await shot('hint-pass');
  await page.locator('#activeFilterText button').first().click();
  check(await count() === all && !await page.locator('#hiddenCinemas').isVisible(), 'removing the chip brings them back');

  await tip.locator('[data-action="dismissFavTip"]').click();
  check(await tip.count() === 0, 'dismissed');
  await page.reload({ waitUntil: 'networkidle' });
  check(!await tip.isVisible(), 'stays dismissed');
  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('hints ok');
})().catch(e => { console.error(e); process.exit(1); });
