// Checks that what you tap on a phone is large enough, and that no text is smaller than 11 px
// (the IMDb logo aside), in every view and in the filter sheet.
// Usage: node tools/check_tap_targets.js http://localhost:8000   (tests/test_tap_targets.py runs it)
const { chromium } = require('playwright');
const MIN = 36;      // px; the two language buttons are 34
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const failures = new Set();
  const browser = await chromium.launch();
  const measure = min => {
    const bad = [];
    const seen = e => { const r = e.getBoundingClientRect(); return r.width > 1 && r.height > 1 && getComputedStyle(e).visibility !== 'hidden'; };
    for (const e of document.querySelectorAll('header button, #locationBar button, #filterBar button, #filterPanel button, #savedFilms summary, #contentContainer button, #contentContainer a[href], main button')) {
      if (!seen(e)) continue;
      const own = e.getBoundingClientRect(), after = getComputedStyle(e, '::after');
      const h = after.position === 'absolute' && after.content !== 'none' ? Math.max(own.height, parseFloat(after.height) || 0) : own.height;
      const title = e.closest('h2, h3') && own.height >= 20;   // a large title is an easy target already
      if (h < (e.matches('.ui-lang-btn') ? 34 : min) && !title) bad.push(`${Math.round(h)} px high: ${(e.innerText || e.getAttribute('aria-label') || '').trim().slice(0, 40)} (${e.id || e.dataset.action || e.className.slice(0, 40)})`);
    }
    for (const e of document.querySelectorAll('main *, header *')) {
      if (!seen(e) || ![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
      const size = parseFloat(getComputedStyle(e).fontSize);
      if (size < 11 && e.textContent.trim() !== 'IMDb') bad.push(`text of ${size} px: ${e.textContent.trim().slice(0, 30)}`);
    }
    // Nothing may stick out of its card.
    for (const card of document.querySelectorAll('.timeline-row, #contentContainer > article')) {
      const edge = card.getBoundingClientRect().right + 1;
      for (const e of card.querySelectorAll('span, a, button')) if (seen(e) && !e.closest('.truncate') && e.getBoundingClientRect().right > edge) bad.push(`sticks out of its card: ${e.textContent.trim().slice(0, 30)}`);
    }
    return bad;
  };
  await Promise.all([[390, 'now'], [390, 'movie'], [390, 'theater'], [390, 'sheet'], [320, 'now'], [320, 'movie']].map(async ([width, what]) => {
    const context = await browser.newContext({ viewport: { width, height: 844 }, isMobile: true, hasTouch: true, serviceWorkers: 'block' });
    await context.route('**/*', r => new URL(r.request().url()).origin === new URL(base).origin ? r.continue() : r.abort());
    const page = await context.newPage();
    await page.goto(base + '/bioscoop/amsterdam/', { waitUntil: 'networkidle' });
    await page.locator('[data-date]').nth(1).click();   // tomorrow: a full day at any hour
    if (what === 'sheet') { await page.click('#filtersBtn'); await page.evaluate(() => document.querySelector('[data-action="toggleKidsFilter"]').click()); }
    else await page.click(`.view-btn[data-view="${what}"]`);
    await page.waitForTimeout(500);
    for (const b of await page.evaluate(measure, MIN)) failures.add(`${what} at ${width} px: ${b}`);
    await context.close();
  }));
  await browser.close();
  if (failures.size) { console.error([...failures].slice(0, 40).map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('tap targets ok');
})().catch(e => { console.error(e); process.exit(1); });
