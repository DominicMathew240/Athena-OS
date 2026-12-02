// Browser regression for the actual training-frame markup and styles; no server or private data required.
const path = require('path');
const fs = require('fs');
const assert = require('assert/strict');
const roots = [process.env.PLAYWRIGHT_NODE_MODULES, path.join(__dirname, '.smoke/node_modules'), path.join(process.cwd(), 'node_modules')].filter(Boolean);
let chromium;
for (const root of roots) {
  try { ({ chromium } = require(path.resolve(root, 'playwright'))); break; } catch { /* try another development install */ }
}
if (!chromium) throw new Error('Install Playwright in web/scripts/.smoke or set PLAYWRIGHT_NODE_MODULES');
const root = path.resolve(__dirname, '..');
const template = fs.readFileSync(path.join(root, 'projects/templates/projects/operations.html'), 'utf8');
const fragment = template.match(/<section class="a-card step" id="training-frame-section"[\s\S]*?<\/section>/)[0].replace(' hidden>', '>');
const styles = ['tokens.css', 'app.css', 'operation-training-frames.css'].map(f => fs.readFileSync(path.join(root, 'projects/static/projects', f), 'utf8')).join('\n');
(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    for (const width of [390, 768, 1440]) for (const theme of ['light', 'dark']) for (const [w, h] of [[1600, 900], [900, 1600]]) {
      const page = await browser.newPage({ viewport: { width, height: 800 } });
      await page.setContent(`<html data-theme="${theme}"><head><style>${styles}</style></head><body class="a-body"><main style="padding:16px">${fragment}</main></body></html>`);
      await page.evaluate(([w, h]) => {
        const image = document.querySelector('#training-frame-image');
        image.src = `data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}"><rect width="100%" height="100%" fill="gray"/></svg>`;
        image.hidden = false;
        document.querySelector('#training-frame-canvas').hidden = false;
      }, [w, h]);
      await page.locator('#training-frame-image').evaluate(img => img.decode());
      const result = await page.evaluate(() => {
        const img = document.querySelector('#training-frame-image'), canvas = document.querySelector('#training-frame-canvas');
        const rect = el => { const r = el.getBoundingClientRect(); return {x:r.x, y:r.y, width:r.width, height:r.height}; };
        const stage = document.querySelector('.training-frame-stage');
        const input = document.querySelector('#training-frame-label');
        const select = document.querySelector('#training-frame-example');
        return {img:rect(img), canvas:rect(canvas), scroll:document.documentElement.scrollWidth, viewport:innerWidth, border:getComputedStyle(stage).borderTopWidth, input:getComputedStyle(input).backgroundColor, select:getComputedStyle(select).backgroundColor};
      });
      for (const k of ['x', 'y', 'width', 'height']) assert.ok(Math.abs(result.img[k] - result.canvas[k]) < 1, `${width} ${theme} ${w}x${h}: overlay ${k}: ${JSON.stringify(result)}`);
      assert.ok(Math.abs(result.img.width / result.img.height - w / h) < .01, `image aspect ratio ${width} ${theme} ${w}x${h}`);
      assert.ok(result.scroll <= result.viewport, `overflow ${width} ${theme}`);
      assert.equal(result.border, '1px');
      assert.equal(result.input, result.select);
      assert.notEqual(result.input, 'rgba(0, 0, 0, 0)');
      console.log(`PASS ${width} ${theme} ${w}x${h}`);
      await page.close();
    }
  } finally { await browser.close(); }
})().catch(e => { console.error(e); process.exitCode = 1; });
