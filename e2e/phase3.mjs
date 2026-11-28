// Phase 3 acceptance test (docs/BUILD_PLAN.md section 9, P3-E): build the commons run in the browser,
// log it under a role with consent, record it, open the share link in a page where every /api
// request is blocked, replay it to the end, and export a WebM over 1 KB. Two variants: the role
// agrees to logging and replay only, so the link must leave the session log out and say so; then
// the role agrees to sharing as well, so the replay must list its logged actions. Last, a project
// saved to the local library must reopen after a page reload.
//
// Needs the service on port 8000 and the editor on port 5173 (or MEKHANE_WEB_URL). Uses the
// Playwright library already installed on the machine; it installs nothing. See e2e/README.md.

import { createRequire } from 'node:module';
import { execSync } from 'node:child_process';
import { statSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const URL = process.env.MEKHANE_WEB_URL || 'http://localhost:5173';
const TIMEOUT = Number(process.env.MEKHANE_SMOKE_TIMEOUT || 15000);
const VIDEO_TIMEOUT = Number(process.env.MEKHANE_VIDEO_TIMEOUT || 90000);
const ALLOW_REST = process.env.MEKHANE_ALLOW_REST === '1';
const ROLE = 'Hub A';
const LIVE_STEPS = 8;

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
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
await context.grantPermissions(['clipboard-read', 'clipboard-write'], { origin: new globalThis.URL(URL).origin }).catch(() => {});
context.setDefaultTimeout(TIMEOUT);

const pageErrors = [];
let current = null; // the page to photograph on failure

async function newPage() {
  const page = await context.newPage();
  page.on('pageerror', (err) => pageErrors.push(err.message));
  page.on('dialog', (d) => d.accept());
  current = page;
  return page;
}

const testid = (id) => `[data-testid="${id}"]`;
const waitFor = (page, fn, arg, timeout = TIMEOUT) => page.waitForFunction(fn, arg, { timeout });
const text = async (page, id) => (await page.getByTestId(id).textContent()).trim();

/** Open the editor and load the commons example with catch set to 3. */
async function openCommons(page) {
  await page.goto(URL);
  await page.getByTestId('examples').click();
  const item = page.getByTestId('example-commons');
  try {
    await item.waitFor({ state: 'visible' });
  } catch {
    throw new Error(`The commons example did not appear (service status: ${await text(page, 'service-status').catch(() => '?')}). Is mekhane-service running?`);
  }
  await item.click();
  await page.waitForFunction((sel) => document.querySelector(sel)?.textContent?.trim() === '20', testid('node-fish-amount'));
  await page.getByTestId('param-catch-value').fill('3');
  await page.getByTestId('param-catch-value').press('Tab');
  console.log('  loaded the commons example and set catch to 3');
}

/** Switch logging on, fill the workshop details, and grant consent for the role. */
async function startLogging(page, items) {
  // The switch stays off until the workshop details are saved, so click it rather than check it.
  await page.getByTestId('session-toggle').click();
  await page.getByTestId('workshop-dialog').waitFor({ state: 'visible' });
  await page.getByTestId('workshop-title').fill('Phase 3 acceptance workshop');
  await page.getByTestId('workshop-organiser').fill('mekhane test team');
  await page.getByTestId('workshop-contact').fill('test@example.org');
  await page.getByTestId('workshop-save').click();
  await page.getByTestId('session-role').fill(ROLE);
  await page.getByTestId('session-role').press('Enter');
  await page.getByTestId('consent-dialog').waitFor({ state: 'visible' });
  await page.getByTestId('consent-item-log').waitFor({ state: 'visible' });
  check(await page.getByTestId('consent-agree').isDisabled(), 'Agree was enabled before the required statements were ticked');
  for (const key of items) await page.getByTestId(`consent-item-${key}`).check();
  await page.getByTestId('consent-agree').click();
  await waitFor(page, () => document.querySelector('[data-testid="logging-badge"]')?.dataset.state === 'on');
  console.log(`  logging as ${ROLE}, consent: ${items.join(', ')} (badge: ${await text(page, 'logging-badge')})`);
}

/** One Step, then Play until LIVE_STEPS steps have run or the run ends. */
async function runLive(page) {
  await page.getByTestId('speed').selectOption('10');
  await page.getByTestId('step').click();
  await waitFor(page, () => document.querySelector('[data-testid="run-status"]')?.dataset.step === '0');
  const transport = await page.getByTestId('run-status').getAttribute('data-transport');
  check(transport === 'websocket' || ALLOW_REST, `The live session used ${transport || 'nothing'}, not the WebSocket at /api/live (set MEKHANE_ALLOW_REST=1 to accept the HTTP fallback)`);
  await page.getByTestId('play').click();
  await waitFor(page, (steps) => {
    const d = document.querySelector('[data-testid="run-status"]')?.dataset;
    return d?.ended === 'true' || Number(d?.step) >= steps - 1;
  }, LIVE_STEPS);
  if (await page.getByTestId('run-status').getAttribute('data-ended') !== 'true') {
    await page.getByTestId('pause').click();
    await page.getByTestId('play').waitFor({ state: 'visible' });
  }
  const last = Number(await page.getByTestId('run-status').getAttribute('data-step'));
  const ended = await page.getByTestId('run-status').getAttribute('data-ended') === 'true';
  check(last + 1 <= LIVE_STEPS + 1, `The live session ran ${last + 1} steps, more than ${LIVE_STEPS}`);
  console.log(`  live session over ${transport}: ${last + 1} steps${ended ? ', ended by the end condition' : ''}; fish reads ${await text(page, 'node-fish-amount')}`);
  return { steps: last + 1, ended };
}

/** Save a recording, check the file downloads, and return the share link. */
async function record(page, { expectOmitted }) {
  await page.getByTestId('save-recording').click();
  await page.getByTestId('record-save').click();
  await page.getByTestId('record-result').waitFor({ state: 'visible' });
  check(!(await page.getByTestId('record-mismatch').count()), `The recording differs from the session: ${await text(page, 'record-mismatch').catch(() => '')}`);
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByTestId('download-recording').click()]);
  check(download.suggestedFilename().endsWith('.mekhane-rec.json'), `The recording downloaded as ${download.suggestedFilename()}`);
  await page.getByTestId('share-link').waitFor({ state: 'visible' });
  await page.getByTestId('copy-share-link').click();
  await page.getByTestId('copy-status').waitFor({ state: 'visible' });
  const link = await page.getByTestId('share-link').inputValue();
  check(link.includes('#rec='), 'The share link has no #rec= fragment');
  const omitted = (await page.getByTestId('share-log-omitted').count()) > 0;
  check(omitted === expectOmitted, expectOmitted
    ? 'The dialog did not say the session log was left out of the link'
    : 'The dialog says the session log was left out, though the role agreed to sharing');
  console.log(`  recorded "${download.suggestedFilename()}"; share link ${link.length} characters (${await text(page, 'copy-status')})${omitted ? '; session log left out of the link' : ''}`);
  await page.getByTestId('record-close').click();
  return link;
}

/** Open the link with every /api request blocked, replay to the end, export a WebM. */
async function replay(link, { expectSession }) {
  const page = await newPage();
  // Every attempt to reach /api counts, aborted or not. (The development server's own hot-reload
  // socket is at the page's root, not under /api, and is left out.)
  const attempts = [];
  const isApi = (url) => new globalThis.URL(url).pathname.startsWith('/api');
  page.on('request', (r) => { if (isApi(r.url())) attempts.push(r.url()); });
  page.on('websocket', (ws) => { if (isApi(ws.url())) attempts.push(ws.url()); });
  await page.route('**/api/**', (r) => r.abort());
  await page.goto(link);
  await page.getByTestId('replay-banner').waitFor({ state: 'visible' });
  check(await page.getByTestId('canvas').getAttribute('data-readonly') === 'true', 'The replayed canvas is not read-only');
  console.log(`  replay opened with /api blocked: ${await text(page, 'replay-title')}`);

  await page.getByTestId('replay-play').click();
  await waitFor(page, () => {
    const d = document.querySelector('[data-testid="replay-step"]')?.dataset;
    return !!d && d.index === d.last;
  });
  const fish = await text(page, 'node-fish-amount');
  check(fish === '0', `Expected pool fish to read 0 at the last step, found ${fish}`);
  await page.getByTestId('tab-events').click();
  check((await page.locator(`${testid('events')} [data-kind="end"]`).count()) > 0, 'No end event is listed at the last step');
  console.log(`  played to the last step (${await text(page, 'replay-step')}): fish reads 0 and an end event is listed`);

  if (expectSession) {
    await page.getByTestId('tab-session').click();
    const entries = await page.locator(`${testid('session-entry')}[data-role="${ROLE}"]`).count();
    check(entries > 0, `The replay lists no session entry for ${ROLE}`);
    check(!(await page.getByTestId('replay-log-omitted').count()), 'The replay says the session log was left out, though it is there');
    console.log(`  the replay lists ${entries} session entr${entries === 1 ? 'y' : 'ies'} for ${ROLE}`);
  } else {
    check(!(await page.getByTestId('tab-session').count()), 'The replay lists session entries, though the role did not agree to sharing');
    check(await page.getByTestId('replay-log-omitted').isVisible(), 'The replay does not say the session log was left out');
    console.log('  the replay has no session entries and says the session log was left out');
  }

  const [download] = await Promise.all([
    page.waitForEvent('download', { timeout: VIDEO_TIMEOUT }),
    page.getByTestId('export-video').click(),
  ]);
  const file = join(tmpdir(), `mekhane-phase3-${Date.now()}.webm`);
  await download.saveAs(file);
  const size = statSync(file).size;
  check(download.suggestedFilename().endsWith('.webm'), `The video downloaded as ${download.suggestedFilename()}`);
  check(size > 1024, `The WebM is ${size} bytes, not over 1 KB`);
  console.log(`  exported ${download.suggestedFilename()}: ${size} bytes (${file})`);

  check(attempts.length === 0, `The replay tried to reach the service: ${attempts.join(', ')}`);
  console.log('  the replay made no request to /api');
  await page.close();
}

async function variant(name, items, expectSession) {
  console.log(`Variant: ${name}`);
  const page = await newPage();
  await openCommons(page);
  await startLogging(page, items);
  await runLive(page);
  const link = await record(page, { expectOmitted: !expectSession });
  await replay(link, { expectSession });
  current = page;
  return page;
}

/** A project saved to the library reopens after a reload. */
async function library(page) {
  console.log('Library: save a project, reload, reopen');
  const title = `phase3 e2e ${Date.now()}`;
  await page.getByTestId('library').click();
  await page.getByTestId('library-kind-project').click();
  await page.getByTestId('library-title').fill(title);
  await page.getByTestId('library-save').click();
  const item = page.locator(`${testid('library-item')}[data-title="${title}"]`);
  await item.waitFor({ state: 'visible' });
  await page.reload();
  await page.getByTestId('library').click();
  await item.waitFor({ state: 'visible' });
  await item.getByTestId('library-open').click();
  await page.waitForFunction((sel) => document.querySelector(sel)?.textContent?.trim() === '20', testid('node-fish-amount'));
  const catchValue = await page.getByTestId('param-catch-value').inputValue();
  check(catchValue === '3', `The reopened project has catch ${catchValue}, not 3`);
  console.log(`  reopened "${title}" after a reload: fish reads 20 and catch is 3`);
  await page.getByTestId('library').click();
  await page.locator(`${testid('library-item')}[data-title="${title}"]`).getByTestId('library-delete').click();
  await page.locator(`${testid('library-item')}[data-title="${title}"]`).waitFor({ state: 'detached' });
  console.log('  deleted it again');
}

let failed = false;
try {
  console.log(`Opening ${URL}`);
  await variant('consent to logging and replay only', ['log', 'replay'], false);
  const page = await variant('consent to sharing as well', ['log', 'replay', 'share'], true);
  await library(page);
  check(pageErrors.length === 0, `The pages raised errors: ${pageErrors.join(' | ')}`);
  console.log('PASS: recorded, shared by link, replayed with /api blocked to fish 0 and an end event, exported a WebM over 1 KB; consent governs the session log in the link; the library reopens a project after a reload');
} catch (e) {
  failed = true;
  const shot = join(tmpdir(), `mekhane-phase3-${Date.now()}.png`);
  if (current) await current.screenshot({ path: shot, fullPage: true }).catch(() => {});
  console.error(`FAIL: ${e.message}`);
  if (pageErrors.length) console.error(`Page errors: ${pageErrors.join(' | ')}`);
  console.error(`Screenshot: ${shot}`);
} finally {
  await browser.close();
}
process.exit(failed ? 1 : 0);
