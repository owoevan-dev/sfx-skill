// The page of `sfx.py listen` in real browsers: every file in it is read, a press plays it, the row goes through them all, the keys and the marks
// give the text to copy, and nothing is reported as an error.
//
//   npm ci && npx playwright install --with-deps chromium firefox webkit
//   node listen.mjs PATH/TO/page.html [chromium firefox webkit]
import { pathToFileURL } from 'node:url';
import { chromium, firefox, webkit } from 'playwright';

const ENGINES = { chromium, firefox, webkit };
const [page_path, ...names] = process.argv.slice(2);
if (!page_path) throw new Error('usage: node listen.mjs PAGE [engines]');
const want = (ok, what) => { if (!ok) throw new Error(what); };
let failed = 0;

async function check(name) {
  // Chromium plays without a gesture, so that its audio clock runs headless and the row can be followed; the others may have no sound device to run it
  const browser = await ENGINES[name].launch(name === 'chromium' ? { args: ['--autoplay-policy=no-user-gesture-required', '--mute-audio'], channel: process.env.SFX_BROWSER || undefined } : {});
  const page = await (await browser.newContext({ locale: 'en-US' })).newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  await page.goto(pathToFileURL(page_path).href);
  const n = await page.evaluate(() => DATA.sounds.length);
  want(await page.locator('.row').count() === n, 'a row for each sound');
  want(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), 'the page is wider than its window');
  want(await page.evaluate(() => DATA.sounds.filter(s => s.unsaid).map(s => s.name).join(', ') === at('whose').textContent), 'those of which nobody has said who made them are named, and no others');
  want(await page.locator('#unsaid').isVisible() === await page.evaluate(() => DATA.sounds.some(s => s.unsaid)), 'and nothing is said where there are none');
  if (await page.locator('#unsaid').isVisible()) {
    if (!await page.locator('#whose').isVisible()) await page.locator('#t-unsaid').click();
    want(await page.locator('#whose').isVisible(), 'their names are there for a press');
  }
  for (const [id, lines] of [['credits', 'credits'], ['said', 'said']]) {
    const [shown, all] = await page.evaluate(([id, lines]) => [at(id).textContent, DATA[lines]], [id, lines]);
    want(all.every(line => shown.includes(line)) && !!shown === !!all.length, `the page shows all that its data says under ${id}, and nothing where there is nothing`);
  }

  await page.locator('.play').first().click();
  await page.waitForFunction(() => source !== null || inRow === false && now === 0 && !document.querySelector('.row.now'), null, { timeout: 20000 });
  await page.evaluate(() => stop());
  const read = await page.evaluate(async () => {
    const out = [];
    for (let i = 0; i < DATA.sounds.length; i++) out.push([DATA.sounds[i].name, DATA.sounds[i].seconds, (await sound(i)).duration]);
    return out;
  });
  const wrong = read.filter(([, seconds, heard]) => seconds !== null && !(Math.abs(seconds - heard) < 0.05 + seconds / 50));
  want(!wrong.length, wrong.map(([file, seconds, heard]) => `${file}: ${heard} s in the page, ${seconds} s in the file`).join('; '));
  want(await page.evaluate(() => decoded.size <= HELD), 'more sounds are held decoded than were to be');

  const loop = await page.evaluate(() => DATA.sounds.findIndex(s => s.loop));
  if (loop >= 0) {
    await page.locator('.row').nth(loop).locator('.join').click();
    await page.waitForFunction(() => source && source.loop, null, { timeout: 10000 });
    await page.locator('.row').nth(loop).locator('.play').click();
    want(await page.evaluate(() => source === null), 'a second press stops a loop');
  }
  if (name === 'chromium') {
    const short = await page.evaluate(() => DATA.sounds.findIndex((s, i) => i > 0 && !s.loop && s.seconds !== null && s.seconds < 3));
    if (short > 0) {                                      // one of them heard by itself to its end: the row starts at the top all the same
      await page.locator('.row').nth(short).locator('.play').click();
      await page.waitForFunction(() => source !== null, null, { timeout: 10000 });
      await page.waitForFunction(() => source === null && !document.querySelector('.row.now'), null, { timeout: 10000 });
    }
    await page.evaluate(() => { window.lit = []; const real = light; light = i => { if (i >= 0) window.lit.push(i); return real(i); }; });
    await page.locator('#row').click();
    await page.waitForFunction(() => source !== null, null, { timeout: 10000 });
    await page.keyboard.press('x');
    await page.waitForFunction(count => !inRow && window.lit.length === count, n, { timeout: 120000 });
    want((await page.evaluate(() => window.lit.join())) === [...Array(n).keys()].join(), 'the row goes through them in their order');
    want((await page.locator('#text').inputValue()).includes('Not wanted: ' + read[0][0]), 'the key marks the one that is heard');
  }
  await page.locator('.row').first().locator('.yes').click();
  await page.locator('.row').first().locator('.note').fill('a little higher');
  const text = await page.locator('#text').inputValue();
  want(text.includes('Wanted: ' + read[0][0]) && text.includes(read[0][0] + ': a little higher'), 'the marks are text: ' + text);
  await page.reload();
  want(await page.locator('#text').inputValue() === text, 'the marks are there when the page is opened again');
  await page.locator('#language').selectOption('zh-Hant');
  want(await page.locator('html').getAttribute('lang') === 'zh-Hant', 'the language changes');
  await page.locator('#copy').click();
  if (process.env.SFX_SHOT) await page.screenshot({ path: process.env.SFX_SHOT, fullPage: true });
  want(!errors.length, 'errors in the page: ' + errors.join('; '));
  await browser.close();
  console.log(`${name}: ${n} sounds read and played, marks and keys as they should be`);
}

for (const name of names.length ? names : Object.keys(ENGINES)) {
  try { await check(name); } catch (e) { failed++; console.error(`${name}: ${e.message}`); }
}
process.exit(failed ? 1 : 0);
