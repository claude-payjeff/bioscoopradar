// Fails if a page is wider than the screen on phones (sideways scrolling).
// Usage: node tools/check_mobile_overflow.js http://localhost:8000 [/film/<id>/ /bioscoop/<town>/<cinema>/ ...]
// Needs Playwright with Chromium. tests/test_mobile_layout.py runs it when they are available.
const { chromium, devices } = require('playwright');

const DEVICES = ['iPhone SE', 'iPhone 13', 'iPhone 14 Pro Max', 'iPhone 13 landscape', 'iPad Mini'];
// Film and cinema pages change with the programme: the test passes one of each after the URL.
const PAGES = ['/', '/proef/', '/bioscoop/heerlen/', '/privacy/', ...process.argv.slice(3)];

(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const browser = await chromium.launch();
  let failures = 0;
  for (const name of DEVICES) {
    const context = await browser.newContext({ ...devices[name] });
    const page = await context.newPage();
    for (const path of PAGES) {
      await page.goto(base + path, { waitUntil: 'networkidle' });
      if (path === '/' || path === '/proef/') {  // the filter bar shows once a place is chosen
        await page.click('#cityChips a[data-city="Utrecht"]').catch(() => {});
        await page.waitForTimeout(500);
      }
      const r = await page.evaluate(() => {
        const W = document.documentElement.clientWidth;
        const wide = [...document.querySelectorAll('body *')]
          .filter(e => { const b = e.getBoundingClientRect(); return b.width && b.right > W + 1 && getComputedStyle(e).position !== 'fixed'; })
          .map(e => e.id ? '#' + e.id : e.tagName.toLowerCase() + '.' + String(e.className.baseVal ?? e.className).split(' ')[0]);
        return { W, scrollW: document.documentElement.scrollWidth, wide: wide.slice(0, 5) };
      });
      if (r.scrollW > r.W) {
        failures++;
        console.log(`FAIL ${name} ${path}: page ${r.scrollW}px on a ${r.W}px screen; too wide: ${r.wide.join(', ')}`);
      }
    }
    await context.close();
  }
  await browser.close();
  console.log(failures ? `${failures} page(s) scroll sideways` : 'no sideways scrolling');
  process.exit(failures ? 1 : 0);
})();
