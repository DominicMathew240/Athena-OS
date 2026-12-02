// Real browser, real database, synthetic recording; launched by run_training_frame_browser.py.
const path = require('node:path');
const { createRequire } = require('node:module');
const assert = require('node:assert/strict');
const roots = [process.env.PLAYWRIGHT_NODE_MODULES, path.join(__dirname, '.smoke/node_modules'), path.join(process.cwd(), 'node_modules')].filter(Boolean);
let playwright;
for (const root of roots) {
  try { playwright = createRequire(path.resolve(root) + path.sep)('playwright'); break; } catch (_) { /* try next */ }
}
if (!playwright) throw new Error('Install playwright in web/scripts/.smoke or set PLAYWRIGHT_NODE_MODULES');
const seed = JSON.parse(process.env.SEED_JSON);
(async () => {
  const browser = await playwright.chromium.launch();
  try {
    const page = await browser.newPage({viewport: {width: 1280, height: 900}});
    page.setDefaultTimeout(15000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(process.env.BASE + '/login/');
    await page.locator('#id_username').fill('synthetic');
    await page.locator('#id_password').fill(process.env.ATHENA_SMOKE_PASSWORD);
    await page.locator('button[type=submit]').first().click();
    await page.waitForURL(url => !url.pathname.includes('login'));
    await page.goto(process.env.BASE + '/operations');
    await page.locator(`#draft-list [data-draft-id="${seed.draft}"]`).click();
    await page.locator('#guide-exit').click();
    await page.locator('#training-frame-section').waitFor({state: 'visible'});
    await page.locator('#training-frame-example').selectOption(seed.positive);
    await page.locator('#training-frame-extract').click();
    await page.waitForFunction(() => document.querySelector('#training-frame-image').naturalWidth > 0 && document.querySelector('#training-frame-canvas').width > 0);
    const canvas = page.locator('#training-frame-canvas');
    await canvas.scrollIntoViewIfNeeded();
    const r = await canvas.boundingBox();
    await page.mouse.move(r.x + r.width * .1, r.y + r.height * .2);
    await page.mouse.down();
    await page.mouse.move(r.x + r.width * .4, r.y + r.height * .6, {steps: 5});
    await page.mouse.up();
    await page.locator('#training-frame-boxes li').waitFor();
    await page.locator('#training-frame-save').click();
    await page.getByText('Boxes saved. A reviewer must verify this frame before it can be used for training.').waitFor();
    const readFrames = () => page.evaluate(async op => {
      const response = await fetch(`/api/operations/${op}/training-frames`);
      if (!response.ok) throw new Error(`Frame API returned ${response.status}`);
      return (await response.json()).frames;
    }, seed.operation);
    let frames = await readFrames();
    let positive = frames.find(item => item.example_id === seed.positive);
    assert.equal(positive.boxes.length, 1);
    assert.equal(positive.status, 'candidate');
    for (const [key, expected] of Object.entries({x: .1, y: .2, width: .3, height: .4})) {
      assert.ok(Math.abs(positive.boxes[0][key] - expected) < .015, `${key}: ${positive.boxes[0][key]}`);
    }
    await page.locator('#training-frame-verify').click();
    await page.getByText('Frame and boxes verified. They are now eligible for frozen training data.').waitFor();
    frames = await readFrames();
    positive = frames.find(item => item.example_id === seed.positive);
    assert.equal(positive.status, 'verified');
    assert.equal(positive.boxes.length, 1);
    assert.equal(positive.verified_empty, false);
    await page.reload();
    if (await page.locator('#guide-exit').isVisible()) await page.locator('#guide-exit').click();
    if (!(await page.locator('#training-frame-section').isVisible())) {
      await page.locator(`#draft-list [data-draft-id="${seed.draft}"]`).click();
      await page.locator('#guide-exit').click();
    }
    await page.waitForFunction(id => [...document.querySelector('#training-frame-example').options].some(option => option.value === id), seed.negative);
    await page.locator('#training-frame-example').selectOption(seed.positive);
    // Hold the old example's response while the reviewer changes selection.
    let releasePositive, positiveRequested;
    const requested = new Promise(resolve => { positiveRequested = resolve; });
    const release = new Promise(resolve => { releasePositive = resolve; });
    const frameUrl = `**/api/operations/${seed.operation}/training-frames`;
    await page.route(frameUrl, async route => {
      const request = route.request();
      if (request.method() === 'POST' && request.postDataJSON()?.example_id === seed.positive) {
        const response = await route.fetch();
        positiveRequested();
        await release;
        await route.fulfill({response});
      } else {
        await route.continue();
      }
    });
    await page.locator('#training-frame-extract').click();
    await requested;
    await page.locator('#training-frame-example').selectOption(seed.negative);
    const positiveResponse = page.waitForResponse(response => response.url().endsWith(`/api/operations/${seed.operation}/training-frames`) && response.request().method() === 'POST');
    releasePositive();
    await positiveResponse;
    await page.waitForFunction(() => !document.querySelector('#training-frame-extract').disabled);
    assert.equal(await page.locator('#training-frame-empty').isDisabled(), true, 'A stale extraction must not enable review of the previous example');
    assert.equal(await page.locator('#training-frame-boxes li').count(), 0);
    await page.unroute(frameUrl);
    await page.locator('#training-frame-extract').click();
    await page.waitForFunction(() => document.querySelector('#training-frame-image').naturalWidth > 0 && !document.querySelector('#training-frame-empty').disabled);
    await page.locator('#training-frame-empty').click();
    assert.equal(await page.locator('#training-frame-error').textContent(), '', 'Reviewed-empty action must not reject the selected frame');
    await page.getByText('Reviewed empty. This explicit negative frame can be included in training.').waitFor();
    frames = await readFrames();
    const negative = frames.find(item => item.example_id === seed.negative);
    assert.equal(negative.status, 'verified');
    assert.equal(negative.verified_empty, true);
    assert.equal(negative.boxes.length, 0);
    assert.deepEqual(errors, []);
    console.log('PASS training frames: extract, draw, save, verify, reload and reviewed-empty (database-backed)');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });