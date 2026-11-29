// Items in the editor (docs/BUILD_PLAN.md section 10, iteration 4.1; docs/semantics.md section 16).
//
// Opens the two worked examples of semantics 16.15 and checks, in the browser, what the text derives
// by hand: which beams each pool holds after each step, their grades, and the token a beam becomes.
// Then edits a filter and an item list, and checks that the project the editor saves is the same
// diagram as the example file.
//
// Needs the service on port 8000 and the editor on port 5173 (or MEKHANE_WEB_URL). Uses the Playwright
// library already installed on the machine; it installs nothing. See e2e/README.md.

import { createRequire } from 'node:module';
import { execSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const URL = process.env.MEKHANE_WEB_URL || 'http://localhost:5173';
const API = process.env.MEKHANE_API_URL || 'http://localhost:8000';
const TIMEOUT = Number(process.env.MEKHANE_SMOKE_TIMEOUT || 15000);
const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');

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
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

const { chromium } = await loadPlaywright();
const browser = await chromium.launch();
const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
const page = await context.newPage();
const pageErrors = [];
page.on('pageerror', (err) => pageErrors.push(err.message));
page.setDefaultTimeout(TIMEOUT);
// Opening an example over an edited diagram asks whether to discard the changes: say yes.
page.on('dialog', (d) => d.accept());

const testid = (id) => `[data-testid="${id}"]`;

async function openExample(id) {
  await page.getByTestId('examples').click();
  const item = page.getByTestId(`example-${id}`);
  await item.waitFor({ state: 'visible' });
  await item.click();
}

/** Press Step and wait until the run bar says that step is done. */
async function step(expected) {
  await page.getByTestId('step').click();
  await page.waitForFunction((want) => document.querySelector('[data-testid="run-status"]')?.dataset.step === String(want), expected);
}

const selectNode = (id) => page.getByTestId(`node-${id}`).click();

/** The rows of the "Items held" table of the selected pool: [id, type, attributes]. */
async function held(id, count) {
  await page.waitForFunction(([node, n]) => document.querySelector(`[data-testid="held-${node}"]`)?.dataset.count === String(n), [id, count]);
  return page.locator(`${testid(`held-${id}`)} ${testid('held-item')}`).evaluateAll(
    (rows) => rows.map((r) => [...r.querySelectorAll('td')].map((td) => td.textContent.trim())),
  );
}

async function events() {
  await page.getByTestId('tab-events').click();
  return page.locator(`${testid('events')} ${testid('event')}`).allTextContents();
}

/** Save the project through Export and read the file. */
async function exported() {
  const [download] = await Promise.all([page.waitForEvent('download'), page.getByTestId('export').click()]);
  return JSON.parse(readFileSync(await download.path(), 'utf8'));
}

async function diagramHash(diagram) {
  const res = await fetch(`${API}/api/validate`, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ diagram }) });
  const body = await res.json();
  check(body.ok, `the service rejects the diagram: ${JSON.stringify(body.errors)}`);
  return body.diagram_hash;
}

let failed = false;
try {
  console.log(`Opening ${URL}`);
  await page.goto(URL);

  // ---------------------------------------------------------------- grading (semantics 16.15)
  console.log('Grading: four beams, graded two per step from the top storey down');
  await openExample('grading');
  await page.waitForFunction(() => document.querySelector('[data-testid="node-released-amount"]')?.textContent?.trim() === '4');
  await page.getByTestId('type-beam').waitFor();
  check(await page.getByTestId('type-0-attr-0-name').inputValue() === 'grade', 'the diagram settings do not list the attribute "grade"');
  check(await page.getByTestId('type-0-attr-0-values').inputValue() === 'a, b, c, d', 'the grade values are not shown as a, b, c, d');

  const source = JSON.parse(readFileSync(join(ROOT, 'examples', 'grading.json'), 'utf8'));
  const saved = await exported();
  check(saved.diagram.schema_version === '0.2', `the editor saved schema ${saved.diagram.schema_version}`);
  check(await diagramHash(saved.diagram) === await diagramHash(source.diagram), 'the saved project is not the same diagram as examples/grading.json');
  console.log('  the saved project has the same diagram hash as the example file');

  await step(0);
  await selectNode('graded');
  check(same(await held('graded', 2), [['b2', 'beam', 'grade=a, storey=2'], ['b3', 'beam', 'grade=b, storey=2']]),
    `after step 0, graded holds ${JSON.stringify(await held('graded', 2))}`);
  const first = await events();
  check(first.some((e) => e.includes('inspect: 2 beam from released to grader (b2, b3)')), `step 0 events: ${JSON.stringify(first)}`);
  check(first.some((e) => e.includes('to_a: 1 beam from grader to graded (b2); set grade=a')), `step 0 events: ${JSON.stringify(first)}`);
  console.log('  step 0: graded holds b2 (a) and b3 (b); the events name the beams');

  await step(1);
  check(same((await held('graded', 3)).map((r) => r[0]), ['b3', 'b1', 'b4']), 'after step 1, graded is not b3, b1, b4 in that order');
  await step(2);
  await step(3);
  check(same(await held('graded', 2), [['b3', 'beam', 'grade=b, storey=2'], ['b4', 'beam', 'grade=b, storey=1']]), 'after step 3, graded is not b3 (b), b4 (b)');
  await selectNode('sold');
  check(same((await held('sold', 2)).map((r) => r[0]), ['b2', 'b1']), 'after step 3, sold is not b2, b1');
  console.log('  step 3: sold holds b2, b1 and graded holds b3, b4, as section 16.15 derives');

  // Scrub back to the start: the pool shows what it held then.
  await page.getByTestId('scrubber').fill('1');
  await selectNode('released');
  check(same((await held('released', 2)).map((r) => r[0]), ['b1', 'b4']), 'scrubbed to step 0, released is not b1, b4');

  // Widen the filter on `sell` to grades a and b: three beams are sold in four steps.
  await page.getByTestId('edge-sell-label').click();
  const filter = page.getByTestId('selection-filter');
  check(await filter.inputValue() === "@grade == 'a'", `the filter of sell reads ${await filter.inputValue()}`);
  await filter.fill("@grade <= 'b'");
  for (const s of [0, 1, 2, 3]) await step(s);
  await selectNode('sold');
  check(same((await held('sold', 3)).map((r) => r[0]), ['b2', 'b3', 'b1']), `with the wider filter, sold holds ${JSON.stringify(await held('sold', 3))}`);
  console.log("  with the filter @grade <= 'b', sold holds b2, b3, b1 after four steps");

  // A filter that misuses text is reported by the service, on the connection.
  await page.getByTestId('edge-sell-label').click();
  await filter.fill('@grade + 1 > 0');
  await page.waitForFunction(() => /error/i.test(document.querySelector('[data-testid="validation"]')?.textContent || ''));
  await page.getByTestId('tab-errors').click();
  const errors = await page.getByTestId('errors').textContent();
  check(errors.includes('takes numbers, not text'), `the error list reads: ${errors}`);
  await filter.fill("@grade == 'a'");
  await page.waitForFunction(() => !/error/i.test(document.querySelector('[data-testid="validation"]')?.textContent || 'error'));
  console.log('  a filter that adds 1 to a grade is reported as an error, and clears when put right');

  // Add a beam on storey 3 to the released pool: it is inspected first.
  await selectNode('released');
  await page.getByTestId('add-item-beam').click();
  await page.getByTestId('initial-item-4-id').fill('b9');
  await page.getByTestId('initial-item-4-storey').fill('3');
  await step(0);
  const withNew = await events();
  check(withNew.some((e) => e.includes('inspect: 2 beam from released to grader (b9, b2)')), `after adding b9, step 0 events: ${JSON.stringify(withNew)}`);
  console.log('  a beam added on storey 3 is inspected first, with b2');

  // ---------------------------------------------------------------- tokenise (semantics 16.15)
  console.log('Tokenising: a beam keeps its id and becomes a token');
  await openExample('tokenise');
  await page.waitForFunction(() => document.querySelector('[data-testid="node-yard-amount"]')?.textContent?.trim() === '2');
  await step(0);
  await selectNode('registry');
  check(same(await held('registry', 1), [['b1', 'token', 'grade=a, mass_kg=120, status=listed']]), `after step 0, registry holds ${JSON.stringify(await held('registry', 1))}`);
  await step(1);
  check(same(await held('registry', 2), [['b1', 'token', 'grade=a, mass_kg=120, status=listed'], ['b2', 'token', 'grade=b, mass_kg=120, status=listed']]),
    `after step 1, registry holds ${JSON.stringify(await held('registry', 2))}`);
  await selectNode('yard');
  await held('yard', 0);
  await page.getByTestId('scrubber').fill('0');
  check(same(await held('yard', 2), [['b1', 'beam', 'grade=a, ifc_type=IfcBeam, storey=1'], ['b2', 'beam', 'grade=c, ifc_type=IfcBeam, storey=2']]),
    'at the start, yard does not show b1 and b2 as beams');
  console.log('  b1 and b2 leave as tokens: grade kept or defaulted, storey and IFC type dropped, mass set');

  // ---------------------------------------------------------------- a trader leg that picks items
  console.log('Trading: a leg takes the highest beam that matches its filter');
  const trade = {
    schema_version: '0.2', id: 'trade_items', resolution: 'sorted',
    types: { beam: { kind: 'item', attributes: { storey: { type: 'int' }, tag: { type: 'string' } } } },
    nodes: [
      { id: 'seller', kind: 'pool', initial: { beam: [{ id: 'b1', attrs: { storey: 1 } }, { id: 'b2', attrs: { storey: 3 } }, { id: 'b3', attrs: { storey: 2 } }] } },
      { id: 'buyer', kind: 'pool', initial: { _: 4 } },
      { id: 'deal', kind: 'trader', activation: 'automatic', legs: [
        { from: 'seller', to: 'buyer', type: 'beam', rate: '1', filter: '@storey >= 2', order: [{ by: 'storey', dir: 'desc' }], set: { tag: 'sold' } },
        { from: 'buyer', to: 'seller', rate: '2' },
      ] },
    ],
    connections: [],
  };
  await page.getByTestId('import-file').setInputFiles({ name: 'trade-items.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(trade)) });
  await page.waitForFunction(() => document.querySelector('[data-testid="node-seller-amount"]')?.textContent?.trim() === '3');
  await selectNode('deal');
  check(await page.getByTestId('leg-0-selection-filter').inputValue() === '@storey >= 2', 'the first leg does not show its filter');
  check(await page.getByTestId('leg-0-selection-order-0-dir').inputValue() === 'desc', 'the first leg does not show its order');
  check(await page.getByTestId('leg-0-selection-set-0-value').inputValue() === 'sold', 'the first leg does not show what it sets');
  check(await page.getByTestId('leg-1-selection-filter').count() === 0, 'the second leg, of an amount, offers a filter');
  check(await diagramHash((await exported()).diagram) === await diagramHash(trade), 'the saved trade project is not the diagram that was imported');
  await step(0);
  await selectNode('buyer');
  check(same(await held('buyer', 1), [['b2', 'beam', 'storey=3, tag=sold']]), `after step 0, buyer holds ${JSON.stringify(await held('buyer', 1))}`);
  await step(1);
  check(same((await held('buyer', 2)).map((r) => r[0]), ['b2', 'b3']), 'after step 1, buyer does not hold b2, b3');
  console.log('  the leg shows its filter, order and set; the buyer gets b2 then b3, each tagged sold');

  // ---------------------------------------------------------------- a 0.1 diagram stays 0.1
  await openExample('logo');
  await page.waitForFunction(() => document.querySelector('[data-testid="node-p-amount"]')?.textContent?.trim() === '7');
  const logo = await exported();
  check(logo.diagram.schema_version === '0.1' && !('types' in logo.diagram), 'a diagram without items was not saved as schema 0.1');
  const logoSource = JSON.parse(readFileSync(join(ROOT, 'examples', 'logo.json'), 'utf8'));
  check(await diagramHash(logo.diagram) === await diagramHash(logoSource.diagram), 'the saved logo project is not the same diagram as examples/logo.json');
  console.log('A diagram without items is still saved as schema 0.1, with the same hash');

  check(pageErrors.length === 0, `the page raised errors: ${pageErrors.join(' | ')}`);
  console.log('PASS: both worked examples of semantics 16.15 show the items the text derives, step by step; a filter and an item list can be edited; a trader leg picks items; saved projects keep their diagram hash');
} catch (e) {
  failed = true;
  console.error(`FAIL: ${e.message}`);
} finally {
  await browser.close();
}
process.exit(failed ? 1 : 0);
