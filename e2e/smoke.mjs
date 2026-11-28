// Smoke test for the mekhane editor: open the logo example, press Step three times, and check that
// pool p reads 56 and the chart has four points (docs/BUILD_PLAN.md section 2, item 5).
//
// Needs the service on port 8000 and the editor on port 5173 (or MEKHANE_WEB_URL). Uses the
// Playwright library already installed on the machine; it installs nothing. See e2e/README.md.

import { createRequire } from 'node:module';
import { execSync } from 'node:child_process';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const URL = process.env.MEKHANE_WEB_URL || 'http://localhost:5173';
const TIMEOUT = Number(process.env.MEKHANE_SMOKE_TIMEOUT || 15000);

/**
 * `import { chromium } from 'playwright'`, falling back to a globally installed copy. Node's ES
 * module loader ignores NODE_PATH and the global folder; `require` honours NODE_PATH, and
 * `npm root -g` names the global folder.
 */
async function loadPlaywright() {
  try {
    return await import('playwright');
  } catch (e) {
    if (e.code !== 'ERR_MODULE_NOT_FOUND') throw e;
  }
  const require = createRequire(import.meta.url);
  try {
    return require('playwright');
  } catch { /* not on NODE_PATH */ }
  let globalRoot = null;
  try { globalRoot = execSync('npm root -g', { encoding: 'utf8' }).trim(); } catch { /* no npm */ }
  if (globalRoot) {
    try { return require(require.resolve('playwright', { paths: [globalRoot] })); } catch { /* not there */ }
  }
  throw new Error('Playwright is not installed where Node can find it (tried a local import, NODE_PATH and npm root -g).');
}

function check(cond, message) {
  if (!cond) throw new Error(message);
}

const { chromium } = await loadPlaywright();
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
const pageErrors = [];
page.on('pageerror', (err) => pageErrors.push(err.message));
page.setDefaultTimeout(TIMEOUT);

const text = (testid) => page.getByTestId(testid).textContent();
const waitForText = (testid, expected) => page.waitForFunction(
  ([id, want]) => document.querySelector(`[data-testid="${id}"]`)?.textContent?.trim() === want,
  [testid, expected],
);

let failed = false;
try {
  console.log(`Opening ${URL}`);
  await page.goto(URL);

  await page.getByTestId('examples').click();
  const logo = page.getByTestId('example-logo');
  try {
    await logo.waitFor({ state: 'visible' });
  } catch {
    const status = await text('service-status').catch(() => '?');
    throw new Error(`The logo example did not appear in the Examples menu (service status: ${status}). Is mekhane-service running?`);
  }
  await logo.click();
  await waitForText('node-p-amount', '7');
  console.log('Loaded the logo example: p reads 7');

  for (let k = 0; k < 3; k += 1) {
    await page.getByTestId('step').click();
    await page.waitForFunction(
      (want) => document.querySelector('[data-testid="run-status"]')?.dataset.step === want,
      String(k),
    );
    console.log(`Step ${k + 1}: p reads ${(await text('node-p-amount')).trim()}`);
  }

  const amount = (await text('node-p-amount')).trim();
  check(amount === '56', `Expected pool p to read 56 after three steps, found ${amount}`);
  const points = await page.getByTestId('chart').getAttribute('data-points');
  check(points === '4', `Expected the chart to have four points, found ${points}`);
  check(pageErrors.length === 0, `The page raised errors: ${pageErrors.join(' | ')}`);
  console.log('PASS: pool p reads 56 after three steps, and the chart has four points');
} catch (e) {
  failed = true;
  const shot = join(tmpdir(), `mekhane-smoke-${Date.now()}.png`);
  await page.screenshot({ path: shot, fullPage: true }).catch(() => {});
  console.error(`FAIL: ${e.message}`);
  if (pageErrors.length) console.error(`Page errors: ${pageErrors.join(' | ')}`);
  console.error(`Screenshot: ${shot}`);
} finally {
  await browser.close();
}
process.exit(failed ? 1 : 0);
