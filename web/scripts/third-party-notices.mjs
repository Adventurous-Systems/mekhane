// Write dist/THIRD-PARTY-NOTICES.txt: every package the built editor bundles, with its licence and
// the licence text it ships. The bundler strips most of these notices from the JavaScript, and their
// licences (MIT, ISC, BSD) ask that they travel with every copy, including a copy served to a browser.
//
// Run after `vite build` (see package.json). Reads node_modules only; installs and fetches nothing.

import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const WEB = join(dirname(fileURLToPath(import.meta.url)), '..');
const OUT = join(WEB, 'dist', 'THIRD-PARTY-NOTICES.txt');

const readJson = (path) => JSON.parse(readFileSync(path, 'utf8'));

/** The folder of package `name` as Node would find it from `from`, walking up node_modules folders. */
function locate(name, from) {
  for (let dir = from; ; dir = dirname(dir)) {
    const candidate = join(dir, 'node_modules', name);
    if (existsSync(join(candidate, 'package.json'))) return candidate;
    if (dir === dirname(dir) || dir === dirname(WEB)) return null;
  }
}

function licenceOf(pkg) {
  if (typeof pkg.license === 'string') return pkg.license;
  if (pkg.license?.type) return pkg.license.type;
  if (Array.isArray(pkg.licenses)) return pkg.licenses.map((l) => l.type || l).join(' OR ');
  return 'not declared';
}

function licenceText(dir) {
  const file = readdirSync(dir).find((f) => /^(licen[cs]e|copying|notice)(\.|$)/i.test(f));
  return file ? readFileSync(join(dir, file), 'utf8').trim() : null;
}

const root = readJson(join(WEB, 'package.json'));
const found = new Map();
const queue = Object.keys(root.dependencies || {}).map((name) => [name, WEB, true]);
while (queue.length) {
  const [name, from, required] = queue.shift();
  const dir = locate(name, from);
  if (!dir) {
    // A peer dependency that is not installed is not bundled either.
    if (required) throw new Error(`cannot find ${name} from ${from}; run npm ci first`);
    continue;
  }
  const pkg = readJson(join(dir, 'package.json'));
  const key = `${pkg.name}@${pkg.version}`;
  if (found.has(key)) continue;
  found.set(key, { name: pkg.name, version: pkg.version, licence: licenceOf(pkg), text: licenceText(dir) });
  for (const dep of Object.keys(pkg.dependencies || {})) queue.push([dep, dir, true]);
  // npm installs peer dependencies too, and a bundler bundles them wherever they are imported.
  for (const dep of Object.keys(pkg.peerDependencies || {})) queue.push([dep, dir, false]);
}

const entries = [...found.values()].sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : a.version < b.version ? -1 : 1));
const rule = '-'.repeat(78);
const lines = [
  'The mekhane editor bundles the packages below. Each keeps its own licence; the text each package',
  'ships is reproduced here. The editor itself is licensed under AGPL-3.0-or-later (see LICENSE in',
  'the source repository), or under a commercial licence from Adventurous Systems Ltd.',
  '',
  ...entries.map((e) => `  ${e.name} ${e.version}: ${e.licence}`),
  '',
];
for (const e of entries) {
  lines.push(rule, `${e.name} ${e.version}`, `Licence: ${e.licence}`, '', e.text || '(The package ships no licence file; its package.json declares the licence above.)', '');
}
writeFileSync(OUT, `${lines.join('\n')}\n`);
console.log(`wrote ${OUT}: ${entries.length} packages`);
