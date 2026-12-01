// How numbers, expressions and resource types are shown on the canvas and in the results: one compact
// number format, short forms of long expressions, and a fixed colour per resource type.

const TIERS = [
  [1e12, 'T'],
  [1e9, 'B'],
  [1e6, 'M'],
  [1e3, 'K'],
];

const exact = new Intl.NumberFormat('en-GB', { maximumFractionDigits: 2 });

/** The exact value with thousands separators, for titles and tooltips. */
export function exactNumber(n) {
  return typeof n === 'number' && Number.isFinite(n) ? exact.format(n) : String(n ?? '');
}

/**
 * One compact format everywhere: whole numbers up to 9,999 as they are, then one decimal and an
 * uppercase suffix (12.3K, 1.9M, 200.2B). A fraction below 10,000 keeps at most one decimal.
 */
export function compactNumber(n, digits = 1) {
  if (typeof n !== 'number' || !Number.isFinite(n)) return String(n ?? '');
  const a = Math.abs(n);
  if (a < 10000) {
    if (Number.isInteger(n)) return String(n);
    const r = Math.round(n * 10) / 10;
    return Number.isInteger(r) ? String(r) : r.toFixed(1);
  }
  const sign = n < 0 ? '-' : '';
  // Smallest tier whose rounded value stays below 1,000, so 999,960 reads 1.0M, not 1000.0K.
  for (let i = TIERS.length - 1; i >= 0; i -= 1) {
    const [size, suffix] = TIERS[i];
    if (a < size) continue;
    const f = 10 ** digits;
    const v = Math.round((a / size) * f) / f;
    if (v < 1000 || i === 0) return `${sign}${v.toFixed(digits)}${suffix}`;
  }
  return String(n);
}

/**
 * A tick formatter for an axis spanning `min` to `max`: compact, with as many decimals (one to three)
 * as it takes for ticks on a narrow range of a large number (200.01B, 200.02B) to differ.
 */
export function axisFormatter(min, max) {
  const top = Math.max(Math.abs(min), Math.abs(max));
  const range = Math.abs(max - min);
  let digits = 1;
  if (top >= 10000 && range > 0) {
    const size = TIERS.find(([sz]) => top >= sz)?.[0] || 1;
    // Ticks fall about a quarter of the range apart; give them enough decimals to tell apart.
    digits = Math.max(1, Math.min(3, Math.ceil(-Math.log10(range / size / 4))));
  }
  return (v) => compactNumber(v, digits);
}

/** `a` and `b` compact, with as many decimals (up to three) as it takes for them to read differently. */
export function compactPair(a, b) {
  for (let d = 1; d <= 3; d += 1) {
    const x = compactNumber(a, d);
    const y = compactNumber(b, d);
    if (x !== y || d === 3) return [x, y];
  }
  return [compactNumber(a), compactNumber(b)];
}

/** A change, with its sign: +12.3K, -4, 0. */
export function signedCompact(n) {
  if (typeof n !== 'number' || !Number.isFinite(n)) return String(n ?? '');
  return n > 0 ? `+${compactNumber(n)}` : compactNumber(n);
}

export const SHORT_EXPR = 14;

/** An expression short enough to print on the canvas as it is, or its first characters and an ellipsis. */
export function shortExpression(text, max = SHORT_EXPR) {
  const s = String(text ?? '').replace(/\s+/g, ' ').trim();
  if (s.length <= max) return { text: s, cut: false };
  return { text: `${s.slice(0, max - 2).trimEnd()}…`, cut: true };
}

// Categorical colours for resource types, dark enough for lines and text on white. They avoid the
// colours kept for selection (blue), errors (red), triggers (violet) and activators (teal).
export const TYPE_PALETTE = ['#d9480f', '#1c5fa8', '#5c940d', '#c2255c', '#a87900', '#0b7c99', '#8a5a44', '#9c36b5'];
export const TYPE_NEUTRAL = '#4a5563';
const TYPE_OVERFLOW = '#7b8591';

/**
 * Every resource type the diagram names, sorted, as one string: declared types, pool contents,
 * connection types and trader legs. The default type `_` is left out. A string keeps store selectors stable.
 */
export function typeNamesKey(s) {
  const names = new Set();
  for (const t of s.types || []) if (t?.name) names.add(t.name);
  for (const n of s.nodes || []) {
    if (n.type === 'pool') for (const r of n.data.initial || []) if (r.type) names.add(r.type);
    if (n.type === 'trader') for (const l of n.data.legs || []) if (l.type) names.add(l.type);
  }
  for (const e of s.edges || []) if (e.data?.kind === 'resource' && e.data.type) names.add(e.data.type);
  names.delete('_');
  names.delete('');
  return [...names].sort().join(' ');
}

/** Colour of each type, assigned in sorted order of name so adding a connection does not reshuffle them. */
export function typeColours(key) {
  const map = { _: TYPE_NEUTRAL };
  if (!key) return map;
  key.split(' ').forEach((name, i) => { map[name] = TYPE_PALETTE[i] || TYPE_OVERFLOW; });
  return map;
}

export const colourOf = (colours, type) => colours[type || '_'] || TYPE_NEUTRAL;

/** A pool's starting amounts by type, from its initial rows (items count one each). */
export function initialAmounts(data) {
  const out = {};
  for (const r of data.initial || []) {
    const t = r.type || '_';
    out[t] = (out[t] || 0) + (Array.isArray(r.items) ? r.items.length : r.amount || 0);
  }
  return out;
}
