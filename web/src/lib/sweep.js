// Parameter sweeps (docs/BUILD_PLAN.md section 9): the value lists typed in the parameter panel, the
// service's limits, and the colours that tell sweep lines apart.

export const MAX_SWEEP_RUNS = 500;
export const MAX_SWEEP_STEPS = 200000;

/**
 * Integers separated by commas or spaces; `a..b` stands for every integer from a to b. Returns
 * `{values}` (duplicates dropped, order kept) or `{problem}` with a sentence.
 */
export function parseValues(text) {
  const tokens = String(text || '').split(/[\s,;]+/).filter(Boolean);
  if (!tokens.length) return { problem: 'Type the values to sweep, for example 1, 2, 3 or 1..5.' };
  const values = [];
  for (const t of tokens) {
    const range = /^(-?\d+)\.\.(-?\d+)$/.exec(t);
    if (range) {
      const a = parseInt(range[1], 10);
      const b = parseInt(range[2], 10);
      if (b < a) return { problem: `In ${t} the end is below the start.` };
      if (b - a >= MAX_SWEEP_RUNS) return { problem: `${t} has more than ${MAX_SWEEP_RUNS} values.` };
      for (let v = a; v <= b; v += 1) values.push(v);
    } else if (/^-?\d+$/.test(t)) {
      values.push(parseInt(t, 10));
    } else {
      return { problem: `"${t}" is not a whole number or a range a..b.` };
    }
  }
  return { values: [...new Set(values)] };
}

/** Runs and steps a sweep asks for, and the sentence that says which limit it breaks, if any. */
export function sweepSize(grid, runs, steps) {
  const points = Object.values(grid).reduce((n, list) => n * list.length, 1);
  const total = runs * points;
  let problem = null;
  if (total > MAX_SWEEP_RUNS) problem = `That is ${total} runs; the service runs at most ${MAX_SWEEP_RUNS} at once.`;
  else if (total * steps > MAX_SWEEP_STEPS) problem = `That is ${(total * steps).toLocaleString('en-GB')} steps in all; the service runs at most ${MAX_SWEEP_STEPS.toLocaleString('en-GB')}.`;
  return { points, total, problem };
}

// Parameter values are ordered, so sweep lines take one hue, light to dark. These are steps 250 to
// 700 of the blue ramp, chosen so each set passes the ordinal checks (monotone lightness, visible
// gaps, light end at 2:1 or more on white). Beyond five values the steps would sit too close to tell
// apart, so the colour becomes continuous and the legend shows the scale; the table and the tooltip
// carry each run's value.
const ORDINAL = {
  1: ['#257de0'],
  2: ['#84b9f3', '#0e3d7e'],
  3: ['#84b9f3', '#257de0', '#0e3d7e'],
  4: ['#84b9f3', '#338ced', '#1b64be', '#0e3d7e'],
  5: ['#84b9f3', '#519ced', '#257de0', '#1b64be', '#0e3d7e'],
};
const LIGHT = [0x84, 0xb9, 0xf3];
const DARK = [0x0e, 0x3d, 0x7e];

const hex = (rgb) => `#${rgb.map((c) => Math.round(c).toString(16).padStart(2, '0')).join('')}`;

/** A colour for each of the ordered `values`, and whether the scale is continuous. */
export function rampFor(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const n = sorted.length;
  const colours = new Map();
  if (n <= 5) {
    sorted.forEach((v, i) => colours.set(v, ORDINAL[Math.max(1, n)][i]));
    return { colours, continuous: false };
  }
  const lo = sorted[0];
  const hi = sorted[n - 1];
  for (const v of sorted) {
    const t = hi === lo ? 1 : (v - lo) / (hi - lo);
    colours.set(v, hex(LIGHT.map((c, k) => c + (DARK[k] - c) * t)));
  }
  return { colours, continuous: true, from: hex(LIGHT), to: hex(DARK) };
}

/** One colour for runs that differ only in their seed: identity carries no meaning there. */
export const ENSEMBLE = '#257de0';
