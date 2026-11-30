// The audition page with an earlier render, in real browsers: it decodes both versions' clips, each press plays the version its card
// is on, a loop goes over at its spot, and the copied feedback names both renders.
//
//   node rounds.mjs PATH/TO/audition.html [chromium firefox webkit]
import { pathToFileURL } from 'node:url';
import { chromium, firefox, webkit } from 'playwright';

const ENGINES = { chromium, firefox, webkit };
const [page_path, ...names] = process.argv.slice(2);
if (!page_path) throw new Error('usage: node rounds.mjs PAGE [engines]');
const url = pathToFileURL(page_path).href;
let failed = 0;

async function check(name) {
  const browser = await ENGINES[name].launch();
  const page = await (await browser.newContext({ locale: 'en-US' })).newPage();
  const errors = [];
  page.on('pageerror', e => errors.push(String(e)));
  page.on('console', m => { if (m.type() === 'error') errors.push(m.text()); });
  await page.goto(url);
  const expected = await page.evaluate(() => ({
    changed: DATA.sounds.filter(s => s.before && s.use !== 'loop').map(s => s.id),
    loop: (DATA.sounds.find(s => s.before && s.use === 'loop') || {}).id,
    quiet: document.querySelectorAll('[data-quiet]').length,
  }));
  if (!expected.changed.length || !expected.loop) throw new Error(`the page holds nothing to compare: ${JSON.stringify(expected)}`);
  const sound = expected.changed[0];
  await page.evaluate(() => {
    window.started = [];
    const start = AudioBufferSourceNode.prototype.start;
    AudioBufferSourceNode.prototype.start = function (...a) { window.started.push({ buffer: this.buffer, offset: a[1] || 0, loop: this.loop }); return start.apply(this, a); };
  });
  const played = async (id, which) => {
    const before = await page.evaluate(() => window.started.length);
    await page.locator(`button[id="${id}"]`).click();
    await page.waitForFunction(n => window.started.length > n, before, { timeout: 60000 });
    return page.evaluate(([s, w]) => {
      const all = w === 'before' ? oldBuffers : buffers;
      return window.started[window.started.length - 1].buffer === all[`${s}/1`];
    }, [sound, which]);
  };
  if (!await played(`was-${sound}`, 'before')) throw new Error('the previous version is not what played');
  if (!await played(`now-${sound}`, 'now')) throw new Error('this version is not what played');
  const shown = await page.evaluate(id => ['v', 'b'].map(k => getComputedStyle(document.getElementById(`${k}-${id}-1`).parentElement).display !== 'none'), sound);
  if (!(shown[0] && !shown[1])) throw new Error(`the numbers of the version that is not chosen still show: ${shown}`);

  // a loop goes on from the spot it has reached
  await page.locator(`button[id="was-${expected.loop}"]`).click();
  await page.waitForTimeout(700);
  const spots = await page.evaluate(id => ({ old: loops[id].src.buffer === oldBuffers[`${id}/1`], at: ctx.currentTime - loops[id].at }), expected.loop);
  if (!spots.old) throw new Error('the previous loop is not what plays');
  const card = page.locator('.card', { has: page.locator(`button[id="was-${expected.loop}"]`) });
  if (!await card.getByRole('button', { name: 'stop', exact: true }).isVisible()) throw new Error('the previous loop cannot be stopped');
  await page.locator(`button[id="now-${expected.loop}"]`).click();
  await page.waitForTimeout(100);
  const after = await page.evaluate(id => ({ now: loops[id].src.buffer === buffers[`${id}/1`], spot: loops[id].spot }), expected.loop);
  if (!after.now) throw new Error('the loop did not go over to this version');
  if (Math.abs(after.spot - spots.at) > 0.25) throw new Error(`the loop did not go on from its spot: ${after.spot} after ${spots.at}`);
  await page.evaluate(id => stopLoop(id), expected.loop);

  // the box leaves only what changed, the vote is in what is copied, and it names both renders
  await page.locator('#onlychanged').check();
  if (await page.locator('[data-quiet]:visible').count() !== 0) throw new Error('what did not change still shows');
  await page.locator(`button[id="against-${sound}-better"]`).click();
  const feedback = JSON.parse(await page.locator('#feedback').inputValue());
  if (feedback.sounds[sound].against_previous !== 'better') throw new Error('the feedback does not hold the vote');
  if (!feedback.previous_render || !feedback.previous_id || !feedback.render_id) throw new Error('the feedback does not name both renders');
  if (errors.length) throw new Error(errors.join(' | '));
  await browser.close();
  return `${expected.changed.length} changed sounds, ${expected.quiet} not`;
}

for (const name of names.length ? names : Object.keys(ENGINES)) {
  try {
    console.log(`${name}: ${await check(name)}`);
  } catch (e) {
    failed += 1;
    console.log(`${name}: FAILED: ${e.message}`);
  }
}
process.exit(failed ? 1 : 0);
