// Checks moving settings to another device: the link holds favourites, saved films and pass (never the
// place), leaves the address at once, shows what is in it and adds that only after a press.
// Usage: node tools/check_transfer.js http://localhost:8000 [folder for screenshots]   (tests/test_transfer.py runs it)
const { chromium } = require('playwright');
(async () => {
  const base = process.argv[2] || 'http://localhost:8000';
  const shots = process.argv[3];
  const failures = [];
  // A film that is on now: titles come and go.
  const { films } = await (await fetch(`${base}/data/films.json`)).json();
  const [FILM, { title: TITLE }] = Object.entries(films).find(([, f]) => f.on.length > 5 && !/[<>&]/.test(f.title));
  const browser = await chromium.launch();
  const FAVS = 'bioscoopradar_favorites_v1', SAVED = 'bioscoopradar_saved_films_v1', PASS = 'bioscoopradar_pass_v1', LOC = 'bioscoopradar_location_v1';

  async function device(name, stored = {}, options = {}) {
    const context = await browser.newContext({ viewport: { width: 390, height: 844 }, serviceWorkers: 'block', permissions: ['clipboard-read', 'clipboard-write'], ...options });
    const asked = [];
    await context.route('**/*', r => {
      asked.push(r.request().url());
      return new URL(r.request().url()).origin === new URL(base).origin ? r.continue() : r.abort();
    });
    await context.addInitScript(s => {
      if (sessionStorage.getItem('set')) return;
      sessionStorage.setItem('set', '1');
      for (const [k, v] of Object.entries(s)) localStorage.setItem(k, v);
    }, stored);
    const page = await context.newPage();
    page.on('pageerror', e => failures.push(`${name}: page error: ${e.message}`));
    page.on('console', m => { if (/Content Security Policy/i.test(m.text())) failures.push(`${name}: ${m.text()}`); });
    const check = (ok, what, got) => { if (!ok) failures.push(`${name}: ${what}${got === undefined ? '' : ` (got ${JSON.stringify(got)})`}`); };
    const shot = async n => { if (shots) await page.screenshot({ path: `${shots}/transfer-${n}.png` }); };
    const kept = () => page.evaluate(([f, s, p]) => ({ favs: JSON.parse(localStorage.getItem(f) || '[]'), films: JSON.parse(localStorage.getItem(s) || '[]'), pass: localStorage.getItem(p) }), [FAVS, SAVED, PASS]);
    const open = path => page.goto(base + path, { waitUntil: 'networkidle' });
    return { context, page, check, shot, kept, open, asked, dialog: page.locator('#transferDialog') };
  }

  // The first device: from the footer of a town page.
  const a = await device('sender', {
    [FAVS]: JSON.stringify(['kriterion-amsterdam', 'verkadefabriek-den-bosch-gone', 'slachtstraat-utrecht']),
    [SAVED]: JSON.stringify([{ id: FILM, title: TITLE }, { id: 'nowhere-now', title: "L'été_à. ~Paris~ & <b>zo</b>" }]),
    [PASS]: 'cineville', [LOC]: JSON.stringify({ location: { label: 'Geheimdorp', lat: 52.1, lon: 5.1, source: 'gps' }, radiusKm: 15 }),
  });
  await a.open('/bioscoop/utrecht/');
  a.check(!a.asked.some(u => /transfer\.js|qrcode/.test(u)), 'nothing extra loaded before it is opened');
  await a.page.locator('footer [data-action="openTransfer"]').click();
  await a.dialog.waitFor();
  a.check(/2 favoriete bioscopen, 2 bewaarde films en Cineville-pas/.test(await a.dialog.innerText()), 'says what goes along', await a.dialog.innerText());
  a.check(await a.dialog.locator('svg[role="img"]').isVisible(), 'a QR code');
  await a.shot('send');
  await a.dialog.locator('[data-copy]').click();
  const link = await a.page.evaluate(() => navigator.clipboard.readText());
  a.check(link.startsWith(`${base}/#overzetten=1_f.`), 'a link to the home page', link);
  a.check(!/Geheim|52\.1|utrecht\//i.test(link), 'without the place');
  a.check(!await a.dialog.isVisible(), 'closed after copying');

  // The second: something of its own, opens the link.
  const b = await device('receiver', { [FAVS]: '["lab111-amsterdam"]', [SAVED]: JSON.stringify([{ id: FILM, title: TITLE }]) });
  await b.open(link.slice(base.length));
  await b.dialog.waitFor();
  b.check(!(await b.page.evaluate(() => location.href)).includes('overzetten'), 'out of the address at once');
  b.check(!b.asked.some(u => u.includes('overzetten') || u.includes('nowhere-now')), 'in no request at all');
  const shown = await b.dialog.innerText();
  b.check(/Kriterion/.test(shown) && shown.includes(TITLE) && shown.includes("L'été_à. ~Paris~ & <b>zo</b>") && /Cineville/.test(shown), 'shows what is in it', shown);
  await b.shot('receive');
  b.check((await b.kept()).favs.length === 1, 'nothing added yet');
  await b.dialog.locator('[data-add]').click();
  const now = await b.kept();
  b.check(now.favs.sort().join() === 'kriterion-amsterdam,lab111-amsterdam,slachtstraat-utrecht', 'favourites added to its own', now.favs);
  b.check(now.films.map(f => f.id).join() === `${FILM},nowhere-now` && now.films[1].title === "L'été_à. ~Paris~ & <b>zo</b>", 'films added once', now.films);
  b.check(now.pass === 'cineville', 'the pass');
  b.check(!await b.page.locator('#setLocationHint').isVisible() && /Kriterion|LAB111|Slachtstraat/.test(await b.page.locator('#contentContainer').innerText()), 'the home page shows the own cinemas at once');

  // The same link again, now into the open page (only the part behind the # changes), then pasted.
  await b.page.evaluate(u => { location.href = u; }, link);
  await b.dialog.waitFor();
  b.check(/staat hier al/.test(await b.dialog.innerText()), 'says that all of it is here');
  await b.dialog.locator('[data-close]').last().click();

  const c = await device('home screen');
  await c.open(`/film/${FILM}/`);
  await c.page.locator('footer [data-action="openTransfer"]').click();
  c.check(/nog geen favoriete bioscopen/.test(await c.dialog.innerText()), 'nothing to send yet');
  await c.shot('empty');
  await c.page.locator('#transferPaste').fill('zomaar iets');
  await c.dialog.locator('form button').click();
  c.check(/geen link met instellingen/.test(await c.dialog.innerText()), 'a wrong link is refused');
  await c.page.locator('#transferPaste').fill(`Kijk: ${link} `);
  await c.page.locator('#transferPaste').press('Enter');
  c.check(/Kriterion/.test(await c.dialog.innerText()), 'a pasted link opens');
  await c.dialog.locator('[data-close]').last().click();
  c.check((await c.kept()).favs.length === 0, '"not now" adds nothing');

  // Links that try something: nothing unknown gets in, and no page breaks.
  const bad = {
    'html': ['1_f.kriterion-amsterdam_s.x-1~%3Cimg%20src%3Dx%20onerror%3Dalert(1)%3E', true],
    'odd ids': ['1_f.constructor.__proto__.../../x_p.toString', false],
    'other version': ['9_f.kriterion-amsterdam', false],
    'damaged title': ['1_s.een-film~%E0%A4%A', true],
    'very long': [`1_f.${'a'.repeat(30000)}`, false],
  };
  await Promise.all(Object.entries(bad).map(async ([name, [code, opens]]) => {
    const d = await device(`bad link, ${name}`);
    await d.open(`/#overzetten=${code}`);
    await d.page.waitForTimeout(400);
    d.check(await d.dialog.isVisible() === opens, opens ? 'opens with what is valid' : 'stays shut');
    if (opens) {
      d.check(await d.dialog.locator('img').count() === 0, 'no markup from the link');
      await d.dialog.locator('[data-add]').click();
      await d.page.reload({ waitUntil: 'networkidle' });
      d.check(await d.page.locator('#contentContainer').isVisible(), 'the page still works');
    }
    d.check((await d.kept()).pass === null, 'no made-up pass');
    await d.context.close();
  }));

  // More than a QR code can hold: the link remains. English, on a computer.
  const many = Array.from({ length: 60 }, (_, i) => ({ id: `een-bewaarde-film-${i}`, title: `Film ${i}` }));
  const e = await device('many films', { [SAVED]: JSON.stringify(many) }, { viewport: { width: 1280, height: 800 } });
  await e.open('/');
  await e.page.locator('.ui-lang-btn[data-ui-lang="en"]').click();
  await e.page.locator('footer [data-action="openTransfer"]').click();
  e.check(/60 saved films/.test(await e.dialog.innerText()) && /too much for a QR code/.test(await e.dialog.innerText()), 'English, and no QR code', (await e.dialog.innerText()).slice(0, 200));
  e.check(await e.dialog.locator('[data-copy]').isVisible() && await e.dialog.locator('svg[role="img"]').count() === 0, 'the link still works');
  await e.page.keyboard.press('Escape');
  e.check(!await e.dialog.isVisible(), 'Escape closes it');

  await browser.close();
  if (failures.length) { console.error(failures.map(f => `- ${f}`).join('\n')); process.exit(1); }
  console.log('settings transfer ok');
})().catch(e => { console.error(e); process.exit(1); });
