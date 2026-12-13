// Recordings (docs/BUILD_PLAN.md section 9): checking the file, reading its trace, comparing two runs.
// Everything here runs in the browser and makes no request.

export const RECORDING_FORMAT = 'mekhane-recording';

/** Version 1 stores the full trace; version 2 stores its compact form (below). Both are read. */
export const RECORDING_VERSIONS = [1, 2];

/** True when `obj` says it is a recording, whatever its version. */
export const isRecording = (obj) => !!obj && typeof obj === 'object' && obj.format === RECORDING_FORMAT;

/**
 * What a `state` event of a run that follows items adds to a history entry (semantics 16.11): where
 * every item is, and in the initial event the items' full records. Nothing for any other run.
 */
export function itemFields(e) {
  if (!e || e.held === undefined) return {};
  const out = { held: e.held || {}, queued: e.queued || {} };
  if (e.items !== undefined) out.items = e.items;
  return out;
}

/**
 * Read a JSON Lines trace: the header first, then events. `state` events become the history (one
 * entry per step, step -1 being the initial state); every other event is grouped by its step.
 */
export function parseTrace(text) {
  if (typeof text !== 'string' || !text.trim()) throw new Error('The recording holds no trace.');
  const lines = text.split('\n').filter((l) => l.length);
  const parsed = lines.map((line, i) => {
    try { return JSON.parse(line); } catch { throw new Error(`Line ${i + 1} of the trace is not valid JSON.`); }
  });
  const header = parsed[0];
  if (!header || header.kind !== 'header') throw new Error('The first line of the trace is not its header.');
  const history = [];
  const eventsByStep = {};
  for (const e of parsed.slice(1)) {
    if (!e || typeof e !== 'object' || !Number.isInteger(e.step)) continue;
    if (e.kind === 'state') history.push({ step: e.step, amounts: e.amounts || {}, registers: e.registers || {}, ...itemFields(e) });
    else (eventsByStep[e.step] ||= []).push(e);
  }
  history.sort((a, b) => a.step - b.step);
  if (!history.length || history[0].step !== -1) throw new Error('The trace has no initial state event (step -1).');
  const ended = Object.values(eventsByStep).some((list) => list.some((e) => e.kind === 'end'));
  return { header, history, eventsByStep, ended, lines: lines.length };
}

// ---------------------------------------------------------------- the compact form of a trace
//
// A version 2 recording stores its trace in compact form (src/mekhane/trace/compact.py; the D18 study,
// option B): every `state` event after the initial one lists what arrived where in that step
// (`arrived`, `entered`) instead of every item's position (`held`, `queued`). What left a pool or a
// delay is every item a flow out of it names. The full trace, which the hash covers, is rebuilt here
// byte for byte. Only the position lists are rewritten: every other value keeps its original text, so
// nothing passes through a JavaScript number.

const PLACES = new Set(['pool', 'delay']);

/** The kind of every node of a project's diagram, by id. */
export function nodeKinds(project) {
  const out = {};
  for (const n of project?.diagram?.nodes || []) if (n && typeof n.id === 'string') out[n.id] = String(n.kind || '');
  return out;
}

/** The top-level members of one line of canonical JSON, as [key, raw text of the value]. */
function members(line) {
  if (line[0] !== '{' || line[line.length - 1] !== '}') throw new Error('a trace line is not an object');
  const out = [];
  let i = 1;
  while (i < line.length - 1) {
    if (line[i] === ',') i += 1;
    const keyStart = i;
    i += 1;
    while (line[i] !== '"') i += line[i] === '\\' ? 2 : 1;
    i += 1;
    const key = JSON.parse(line.slice(keyStart, i));
    if (line[i] !== ':') throw new Error('a trace line is not canonical JSON');
    i += 1;
    const valueStart = i;
    let depth = 0;
    let inString = false;
    for (; i < line.length - 1; i += 1) {
      const c = line[i];
      if (inString) {
        if (c === '\\') i += 1;
        else if (c === '"') inString = false;
      } else if (c === '"') inString = true;
      else if (c === '{' || c === '[') depth += 1;
      else if (c === '}' || c === ']') depth -= 1;
      else if (c === ',' && depth === 0) break;
    }
    out.push([key, line.slice(valueStart, i)]);
  }
  return out;
}

const codePointOrder = (a, b) => {
  const x = [...a];
  const y = [...b];
  for (let k = 0; k < Math.min(x.length, y.length); k += 1) {
    const d = x[k].codePointAt(0) - y[k].codePointAt(0);
    if (d) return d;
  }
  return x.length - y.length;
};

/** Reassemble members as canonical JSON: keys in code point order, as Python's sort_keys has them. */
const assemble = (list) => `{${[...list].sort((a, b) => codePointOrder(a[0], b[0])).map(([k, v]) => `${JSON.stringify(k)}:${v}`).join(',')}}`;

/** Canonical JSON of position lists: objects of ids, which hold only strings. */
const positions = (value) => assemble(Object.entries(value).map(([k, v]) => [k, Array.isArray(v) ? `[${v.map((x) => JSON.stringify(x)).join(',')}]` : positions(v)]));

/** The full trace from its compact form. A full trace comes back unchanged. Throws on a damaged one. */
export function expandTrace(text, kinds) {
  if (typeof text !== 'string' || (text && !text.endsWith('\n'))) throw new Error('The trace does not end with a newline.');
  const lines = text ? text.slice(0, -1).split('\n') : [];
  const out = [];
  let held = null;
  let queued = {};
  let flows = [];
  lines.forEach((line, n) => {
    if (n === 0) { out.push(line); return; }
    let e;
    try { e = JSON.parse(line); } catch { throw new Error(`Line ${n + 1} of the trace is not valid JSON.`); }
    if (e.kind === 'flow') flows.push(e);
    if (e.kind !== 'state') { out.push(line); return; }
    if (e.held !== undefined) {
      held = Object.fromEntries(Object.entries(e.held).map(([p, row]) => [p, Object.fromEntries(Object.entries(row).map(([t, ids]) => [t, [...ids]]))]));
      queued = Object.fromEntries(Object.entries(e.queued || {}).map(([d, ids]) => [d, [...ids]]));
      out.push(line);
    } else if (held === null) {
      if (e.arrived !== undefined || e.entered !== undefined) throw new Error(`Line ${n + 1} of the trace lists arrivals before any positions.`);
      out.push(line);
    } else {
      const gone = {};
      for (const f of flows) {
        if (Array.isArray(f.items) && f.items.length && PLACES.has(kinds[f.from])) {
          gone[f.from] ||= new Set();
          for (const id of f.items) gone[f.from].add(id);
        }
      }
      for (const [place, ids] of Object.entries(gone)) {
        if (kinds[place] === 'pool') {
          for (const t of Object.keys(held[place] || {})) held[place][t] = held[place][t].filter((id) => !ids.has(id));
        } else queued[place] = (queued[place] || []).filter((id) => !ids.has(id));
      }
      for (const [p, row] of Object.entries(e.arrived || {})) {
        for (const [t, ids] of Object.entries(row)) ((held[p] ||= {})[t] ||= []).push(...ids);
      }
      for (const [d, ids] of Object.entries(e.entered || {})) (queued[d] ||= []).push(...ids);
      for (const p of Object.keys(held)) {
        for (const t of Object.keys(held[p])) if (!held[p][t].length) delete held[p][t];
        if (!Object.keys(held[p]).length) delete held[p];
      }
      for (const d of Object.keys(queued)) if (!queued[d].length) delete queued[d];
      const kept = members(line).filter(([k]) => k !== 'arrived' && k !== 'entered');
      out.push(assemble([...kept, ['held', positions(held)], ['queued', positions(queued)]]));
    }
    flows = [];
  });
  return out.map((l) => `${l}\n`).join('');
}

/** The trace of a recording as the engine wrote it: expanded from version 2, as stored in version 1. */
export function fullTrace(recording) {
  return recording?.version === 2 ? expandTrace(recording.trace, nodeKinds(recording.project)) : recording?.trace;
}

/** Check the shape of a recording and read its trace. Throws an Error with a sentence. */
export function readRecording(obj) {
  if (!isRecording(obj)) throw new Error('This is not a mekhane recording.');
  if (!RECORDING_VERSIONS.includes(obj.version)) throw new Error(`Recording version ${obj.version} is not supported; this editor reads versions ${RECORDING_VERSIONS.join(' and ')}.`);
  if (!obj.project || typeof obj.project !== 'object') throw new Error('The recording holds no project.');
  if (!obj.run || typeof obj.run !== 'object') throw new Error('The recording does not say how the run was driven.');
  const trace = parseTrace(fullTrace(obj));
  return { ...trace, title: String(obj.title || obj.project?.title || obj.project?.diagram?.id || 'Untitled recording') };
}

/** Keys sorted at every level, so two states compare equal whatever order their keys came in. */
export function canonical(value) {
  if (Array.isArray(value)) return `[${value.map(canonical).join(',')}]`;
  if (value && typeof value === 'object') {
    return `{${Object.keys(value).sort().map((k) => `${JSON.stringify(k)}:${canonical(value[k])}`).join(',')}}`;
  }
  return JSON.stringify(value);
}

/**
 * Compare two histories of state events. Returns `{identical: true}` or the first step whose state
 * event differs (or exists in one run only), with a sentence saying how.
 */
export function firstDifference(a, b) {
  const byStep = (h) => new Map(h.map((x) => [x.step, x]));
  const ma = byStep(a);
  const mb = byStep(b);
  const steps = [...new Set([...ma.keys(), ...mb.keys()])].sort((x, y) => x - y);
  for (const step of steps) {
    const x = ma.get(step);
    const y = mb.get(step);
    if (!x || !y) {
      return { identical: false, step, why: `${x ? 'the second' : 'the first'} recording has no state for this step (it ${x ? 'ends' : 'ended'} earlier)` };
    }
    const amounts = canonical(x.amounts) !== canonical(y.amounts);
    const registers = canonical(x.registers) !== canonical(y.registers);
    if (amounts || registers) {
      const ids = new Set();
      for (const key of ['amounts', 'registers']) {
        for (const id of new Set([...Object.keys(x[key] || {}), ...Object.keys(y[key] || {})])) {
          if (canonical(x[key]?.[id]) !== canonical(y[key]?.[id])) ids.add(id);
        }
      }
      return { identical: false, step, why: `${[...ids].sort().join(', ')} differ${ids.size === 1 ? 's' : ''}` };
    }
  }
  return { identical: true, step: null, why: null };
}

/**
 * SHA-256 of the trace text as UTF-8, compared with the hash the recording states. Needs Web Crypto,
 * which browsers offer only on secure origins (https, or localhost).
 */
export async function checkTraceHash(recording) {
  if (!globalThis.crypto?.subtle) return { status: 'unavailable', computed: null };
  let text;
  try { text = fullTrace(recording); } catch { return { status: 'mismatch', computed: null }; }
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  const computed = [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, '0')).join('');
  return { status: computed === recording.trace_hash ? 'match' : 'mismatch', computed };
}

/** A file name from a title: characters that file systems refuse become dashes. */
export function fileStem(title, fallback = 'recording') {
  const t = String(title || '').replace(/[\\/:*?"<>|\u0000-\u001f]+/g, '-').replace(/\s+/g, ' ').trim().replace(/^[.-]+|[.-]+$/g, '');
  return (t || fallback).slice(0, 120);
}

/** Save a Blob as a download. */
export function saveBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export function downloadRecording(recording) {
  const text = `${JSON.stringify(recording, null, 2)}\n`;
  saveBlob(new Blob([text], { type: 'application/json' }), `${fileStem(recording.title)}.mekhane-rec.json`);
}

/** The inputs of a run as the recording format keeps them: only steps that had any. */
export function compactInputs(inputsByStep) {
  const out = {};
  for (const [step, list] of Object.entries(inputsByStep || {})) if (Array.isArray(list) && list.length) out[step] = list;
  return out;
}

/** The default title: the project's title (or diagram id), then the parameter values. */
export function defaultTitle(projectTitle, params) {
  const values = Object.entries(params || {}).map(([k, v]) => `${k} ${v}`).join(', ');
  return values ? `${projectTitle}, ${values}` : projectTitle;
}

/** Bytes as kB or MB, in the decimal units browsers and chat tools use for limits. */
export function formatSize(n) {
  if (n < 1000) return `${n} bytes`;
  if (n < 1e6) return `${(n / 1000).toFixed(1)} kB`;
  return `${(n / 1e6).toFixed(2)} MB`;
}
