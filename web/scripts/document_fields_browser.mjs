// Disposable synthetic document-fields end-to-end journey:
// create project -> upload CSV with cell note -> confirm field -> freeze v1 ->
// replace with v2 -> freeze v2 -> compare v1 vs v2 in the console at 390px and 1280px.
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import assert from 'node:assert/strict';

const require = createRequire(import.meta.url);
const { chromium } = require(require.resolve('playwright', { paths: [process.env.PLAYWRIGHT_NODE_MODULES] }));

const base = process.env.ATHENA_QA_BASE;
const session = fs.readFileSync(process.env.ATHENA_QA_SESSION_FILE, 'utf8').trim();
if (!base || !session) throw new Error('Set ATHENA_QA_BASE and ATHENA_QA_SESSION_FILE.');

const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'athena-doc-e2e-'));
const csvV1 = path.join(tmpDir, 'invoices-v1.csv');
const csvV2 = path.join(tmpDir, 'invoices-v2.csv');
fs.writeFileSync(
  csvV1,
  'invoice_number,amount,issued,supplier\nINV-001,100.50,2026-11-19,Acme\nINV-002,not-a-number,03/04/05,Globex\n'
);
fs.writeFileSync(
  csvV2,
  'invoice_number,amount,issued,supplier\nINV-001,100.50,2026-11-19,Acme\nINV-002,250.00,03/04/05,Changed Co\n'
);

const browser = await chromium.launch({ headless: true });
try {
  for (const width of [390, 1280]) {
    const context = await browser.newContext({ viewport: { width, height: 900 }, reducedMotion: 'reduce' });
    try {
      await context.addCookies([{ name: 'sessionid', value: session, url: base }]);
      const page = await context.newPage();
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      await page.goto(base + '/detectors', { waitUntil: 'networkidle' });

      await page.locator('#empty-create:visible, #open-project-dialog:visible').first().click();
      await page.getByTestId('console-recipe-fields').click();
      const projName = `Doc E2E ${width}`;
      await page.locator('#project-name').fill(projName);
      await page.locator('#project-labels').fill('invoice_number, amount:number, issued:date, supplier');
      await page.locator('#create-project-form button[type="submit"]').click();
      await page.waitForSelector('#jump-nav a[data-panel="document-assets-panel"]:not([hidden])');
      await page.locator('#jump-nav a[data-panel="document-assets-panel"]').click();
      await page.waitForSelector('#document-assets-panel.is-current');

      // Upload v1 (contains 1 invalid number + 1 ambiguous date -> 2 cell check notes).
      await page.locator('#document-upload').setInputFiles(csvV1);
      await page.locator('#upload-document').click();
      await page.waitForSelector('#document-list .clip-row');
      const docText = await page.locator('#document-list').innerText();
      assert.match(docText, /cell check notes/i);

      // Confirm one field, wait for confirmation to persist, then go to Make a training set and save snapshot 1.
      await page.locator('#document-list select').selectOption('invoice_number');
      await page.waitForFunction(() => document.querySelector('#document-list select option')?.textContent?.includes('Field confirmed'));
      await page.locator('#jump-nav a[data-panel="dataset-panel"]').click();
      await page.waitForSelector('#dataset-panel.is-current');
      try {
        await page.waitForFunction(() => !document.querySelector('#dataset-save').disabled, { timeout: 10000 });
      } catch (e) {
        const help = await page.locator('#dataset-save-help').innerText();
        const head = await page.locator('#dataset-headline').innerText();
        throw new Error(`dataset-save remained disabled: help="${help}" headline="${head}"`);
      }
      await page.locator('#dataset-save').click();
      await page.waitForFunction(() => document.querySelectorAll('#snapshot-list li').length >= 1);

      // Go back to Document tables, upload v2 alongside v1, confirm field on v2, then save snapshot 2.
      await page.locator('#jump-nav a[data-panel="document-assets-panel"]').click();
      await page.waitForSelector('#document-assets-panel.is-current');
      await page.locator('#document-upload').setInputFiles(csvV2);
      await page.locator('#upload-document').click();
      await page.waitForFunction(() => document.querySelectorAll('#document-list .clip-row').length === 2);
      await page.locator('#document-list .clip-row').nth(1).locator('select').selectOption('invoice_number');
      await page.waitForFunction(() => document.querySelectorAll('#document-list .clip-row')[1]?.querySelector('select option')?.textContent?.includes('Field confirmed'));
      await page.locator('#jump-nav a[data-panel="dataset-panel"]').click();
      await page.waitForSelector('#dataset-panel.is-current');
      await page.waitForFunction(() => !document.querySelector('#dataset-save').disabled, { timeout: 10000 });
      await page.locator('#dataset-save').click();
      await page.waitForFunction(() => document.querySelectorAll('#snapshot-list li').length >= 2);

      // Go to Compare versions and compare v1 vs v2.
      await page.locator('#jump-nav a[data-panel="doc-compare-panel"]').click();
      await page.waitForSelector('#doc-compare-panel.is-current');
      await page.waitForSelector('#doc-compare-form:not([hidden])');
      const refOpts = await page.locator('#doc-compare-reference option').evaluateAll(opts => opts.map(o => o.value).filter(Boolean));
      const candOpts = await page.locator('#doc-compare-candidate option').evaluateAll(opts => opts.map(o => o.value).filter(Boolean));
      assert.ok(refOpts.length >= 2 && candOpts.length >= 2);
      await page.locator('#doc-compare-reference').selectOption(refOpts[1]);
      await page.locator('#doc-compare-candidate').selectOption(candOpts[0]);
      await page.locator('#doc-compare-run').click();
      await page.waitForSelector('#doc-compare-results:not([hidden])');
      const compareText = await page.locator('#doc-compare-results-body').innerText();
      assert.match(compareText, /Changed Co/);
      assert.match(compareText, /Unclear cells/i);

      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0);
      assert.deepEqual(errors, []);
      console.log(`PASS ${width}px: document upload, cell notes, confirm, two snapshots, and compare`);
    } finally {
      await context.close();
    }
  }
} finally {
  await browser.close();
  fs.rmSync(tmpDir, { recursive: true, force: true });
}
