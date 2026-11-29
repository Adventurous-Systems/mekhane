// The diagram model as the editor holds it, and the conversion to and from the schema's JSON.
//
// The canvas keeps xyflow nodes and edges. A node's `type` is its kind and its `data` carries every
// field that kind accepts, with defaults filled in, so the inspector never has to guess. The
// serialiser writes the schema form and leaves out optional fields that sit at their default.

// The newest schema version the editor writes. A diagram that uses no items is still written as 0.1,
// so that its hash, and with it every recording made of it, stays what it was (semantics D19).
export const SCHEMA_VERSION = '0.2';
export const SCHEMA_VERSIONS = ['0.1', '0.2'];
export const ATTR_TYPES = ['int', 'enum', 'string'];
export const ITEMS_MODES = ['tracked', 'counted'];
export const ITEM_ID_RE = /^[A-Za-z0-9_$.-]{1,64}$/;

export const NODE_KINDS = [
  'pool', 'source', 'drain', 'converter', 'gate', 'delay', 'trader', 'register', 'end', 'assertion',
];

export const KIND_LABELS = {
  pool: 'Pool', source: 'Source', drain: 'Drain', converter: 'Converter', gate: 'Gate', delay: 'Delay',
  trader: 'Trader', register: 'Register', end: 'End condition', assertion: 'Assertion',
};

export const CONNECTION_KINDS = ['resource', 'trigger', 'activator'];
export const CONNECTION_PREFIX = { resource: 'r', trigger: 't', activator: 'a' };

export const ACTIVATIONS = ['passive', 'interactive', 'automatic', 'start'];
export const MODES = ['pull', 'push'];
export const HOWS = ['any', 'all'];
export const DISTRIBUTIONS = ['deterministic', 'random'];
export const RESOLUTIONS = ['mm', 'sorted', 'shuffled'];

/** Kinds whose `activation` field the inspector edits (registers have their own toggle). */
export const HAS_ACTIVATION = new Set(['pool', 'source', 'drain', 'converter', 'gate', 'trader']);
export const HAS_MODE = new Set(['pool', 'gate']);
export const HAS_HOW = new Set(['pool', 'source', 'drain', 'gate', 'delay']);

export const ID_RE = /^[a-z][a-z0-9_]*$/;
export const TYPE_RE = /^(_|[a-z][a-z0-9_]*)$/;
export const RESERVED = ['all', 'and', 'or', 'not', 'dice', 'range', 'every', 'min', 'max', 'abs'];

/** Why `id` cannot be used, or null. `taken` holds every other id in the diagram. */
export function idProblem(id, taken) {
  if (!id) return 'An id cannot be empty.';
  if (!ID_RE.test(id)) return 'Use a lower-case letter, then lower-case letters, digits or _.';
  if (RESERVED.includes(id)) return `"${id}" is a word of the expression language.`;
  if (taken.has(id)) return `"${id}" is already used by a node, connection or parameter.`;
  return null;
}

export function takenIds({ nodes, edges, params }, except = null) {
  const taken = new Set();
  for (const n of nodes) taken.add(n.id);
  for (const e of edges) taken.add(e.id);
  for (const p of params) taken.add(p.name);
  if (except != null) taken.delete(except);
  return taken;
}

export function nextId(prefix, taken) {
  for (let i = 1; ; i += 1) {
    const id = `${prefix}_${i}`;
    if (!taken.has(id)) return id;
  }
}

// What a connection or trader leg of an item type may add (semantics 16.5, 16.7): which items it
// takes, in what order, and the attributes it sets on them. `order` holds {by, dir}; `set` holds
// {attr, value}, the value as typed.
const NO_SELECTION = { filter: '', order: [], set: [] };

/** Default data for a node added from the palette. `pools` lets a new trader start with real legs. */
export function defaultNodeData(kind, pools = []) {
  switch (kind) {
    case 'pool': return { activation: 'passive', mode: 'pull', how: 'any', initial: [{ type: '_', amount: 0 }], max: null };
    case 'source': return { activation: 'automatic', how: 'any' };
    case 'drain': return { activation: 'automatic', how: 'any' };
    case 'converter': return { activation: 'passive' };
    case 'gate': return { activation: 'passive', mode: 'pull', how: 'any', distribution: 'deterministic' };
    case 'delay': return { delay: '1', how: 'any' };
    case 'trader': {
      const [a = '', b = ''] = pools;
      return {
        activation: 'passive',
        legs: [
          { from: a, to: b, type: '_', rate: '1', ...NO_SELECTION },
          { from: b, to: a, type: '_', rate: '1', ...NO_SELECTION },
        ],
      };
    }
    case 'register': return { regMode: 'computed', expression: '0', initial: 0 };
    case 'end': return { condition: '0' };
    case 'assertion': return { condition: '1', message: 'Assertion failed' };
    default: throw new Error(`Unknown node kind ${kind}`);
  }
}

export function defaultConnectionData(kind, fromKind) {
  if (kind === 'resource') return { kind, type: '_', rate: fromKind === 'delay' ? 'all' : '1', ...NO_SELECTION };
  if (kind === 'activator') return { kind, condition: '1' };
  return { kind: 'trigger' };
}

// ---------------------------------------------------------------- serialise

function putActivation(out, d) {
  if (d.activation && d.activation !== 'passive') out.activation = d.activation;
}

const INT_TEXT = /^-?\d+$/;
const asValue = (v) => (typeof v === 'string' && INT_TEXT.test(v.trim()) ? parseInt(v, 10) : v);

/** An item's attributes as the schema wants them: blanks left out, whole numbers as numbers. */
function cleanAttrs(attrs, itemType) {
  const out = {};
  for (const [name, value] of Object.entries(attrs || {})) {
    if (value === '' || value == null) continue;
    const decl = itemType?.attributes.find((a) => a.name === name);
    out[name] = !decl || decl.type === 'int' ? asValue(value) : String(value);
  }
  return out;
}

function rowsToObject(rows, types = []) {
  const obj = {};
  for (const r of rows) {
    if (Array.isArray(r.items)) {
      const itemType = types.find((t) => t.name === r.type && t.kind === 'item');
      obj[r.type] = r.items.map((it) => ({ id: it.id, attrs: cleanAttrs(it.attrs, itemType) }));
    } else if (!Array.isArray(obj[r.type])) {
      obj[r.type] = (obj[r.type] || 0) + r.amount;
    }
  }
  return obj;
}

/** Add `filter`, `order` and `set` to a serialised connection or leg, where they are used. */
function putSelection(out, d) {
  if (d.filter && d.filter.trim()) out.filter = d.filter;
  if (d.order?.length) out.order = d.order.map((k) => (k.dir === 'desc' ? { by: k.by, dir: 'desc' } : { by: k.by }));
  if (d.set?.length) {
    out.set = {};
    for (const { attr, value } of d.set) out.set[attr] = String(value ?? '');
  }
  return out;
}

const selects = (d) => !!(d.filter && d.filter.trim()) || !!d.order?.length || !!d.set?.length;

export function serialiseTypes(types) {
  const out = {};
  for (const t of types) {
    if (t.kind === 'fungible') { out[t.name] = { kind: 'fungible' }; continue; }
    const attributes = {};
    for (const a of t.attributes) {
      const decl = { type: a.type };
      if (a.type === 'enum') decl.values = splitValues(a.values);
      if (a.default !== '' && a.default != null) decl.default = a.type === 'int' ? asValue(a.default) : String(a.default);
      attributes[a.name] = decl;
    }
    out[t.name] = { kind: 'item', attributes };
  }
  return out;
}

export const splitValues = (text) => String(text || '').split(',').map((v) => v.trim()).filter(Boolean);

/** Does the diagram use anything that schema 0.1 does not have? */
export function usesItems({ types = [], itemsMode = 'tracked', nodes, edges }) {
  return types.length > 0 || itemsMode !== 'tracked'
    || edges.some((e) => e.data.kind === 'resource' && selects(e.data))
    || nodes.some((n) => (n.type === 'pool' && n.data.initial.some((r) => Array.isArray(r.items)))
      || (n.type === 'trader' && n.data.legs.some(selects)));
}

export function serialiseNode(n, types = []) {
  const d = n.data;
  const out = { id: n.id, kind: n.type };
  switch (n.type) {
    case 'pool':
      putActivation(out, d);
      if (d.mode !== 'pull') out.mode = d.mode;
      if (d.how !== 'any') out.how = d.how;
      out.initial = rowsToObject(d.initial, types);
      if (d.max != null) out.max = d.max;
      break;
    case 'source':
    case 'drain':
      putActivation(out, d);
      if (d.how !== 'any') out.how = d.how;
      break;
    case 'converter':
      putActivation(out, d);
      break;
    case 'gate':
      putActivation(out, d);
      if (d.mode !== 'pull') out.mode = d.mode;
      if (d.how !== 'any') out.how = d.how;
      out.distribution = d.distribution;
      break;
    case 'delay':
      out.delay = d.delay;
      if (d.how !== 'any') out.how = d.how;
      break;
    case 'trader':
      putActivation(out, d);
      out.legs = d.legs.map((l) => putSelection({ from: l.from, to: l.to, type: l.type, rate: l.rate }, l));
      break;
    case 'register':
      if (d.regMode === 'interactive') {
        out.activation = 'interactive';
        out.initial = d.initial;
      } else {
        out.expression = d.expression;
      }
      break;
    case 'end':
      out.condition = d.condition;
      break;
    case 'assertion':
      out.condition = d.condition;
      out.message = d.message;
      break;
    default:
      break;
  }
  return out;
}

export function serialiseEdge(e) {
  const d = e.data;
  const out = { id: e.id, kind: d.kind, from: e.source, to: e.target };
  if (d.kind === 'resource') {
    if (d.type && d.type !== '_') out.type = d.type;
    out.rate = d.rate;
    putSelection(out, d);
  } else if (d.kind === 'activator') {
    out.condition = d.condition;
  }
  return out;
}

/** The diagram exactly as the schema defines it. */
export function serialiseDiagram(s) {
  const { diagramId, resolution, params, nodes, edges, types = [], itemsMode = 'tracked' } = s;
  const p = {};
  for (const { name, value } of params) p[name] = value;
  const v2 = s.schemaVersion === '0.2' || usesItems(s);
  const out = { schema_version: v2 ? '0.2' : '0.1', id: diagramId, resolution, params: p };
  if (v2 && types.length) out.types = serialiseTypes(types);
  if (v2 && itemsMode !== 'tracked') out.items = itemsMode;
  out.nodes = nodes.map((n) => serialiseNode(n, types));
  out.connections = edges.map(serialiseEdge);
  return out;
}

/** The project file. Extra top-level keys read from an imported project (a title, say) are kept. */
export function serialiseProject(s) {
  const layout = {};
  for (const n of s.nodes) layout[n.id] = { x: Math.round(n.position.x), y: Math.round(n.position.y) };
  return { ...(s.extras || {}), format: 'mekhane-project', version: 1, diagram: serialiseDiagram(s), layout };
}

// ---------------------------------------------------------------- import

const ACCEPTED = {
  pool: ['activation', 'mode', 'how', 'initial', 'max'],
  source: ['activation', 'how'],
  drain: ['activation', 'how'],
  converter: ['activation'],
  gate: ['activation', 'mode', 'how', 'distribution'],
  delay: ['delay', 'how'],
  trader: ['activation', 'legs'],
  register: ['activation', 'expression', 'initial'],
  end: ['condition'],
  assertion: ['condition', 'message'],
};

const pick = (v, allowed, dflt) => (allowed.includes(v) ? v : dflt);
const str = (v, dflt) => (v === undefined || v === null ? dflt : String(v));
const int = (v, dflt) => (Number.isInteger(v) ? v : dflt);

function importSelection(raw) {
  return {
    filter: str(raw?.filter, ''),
    order: (Array.isArray(raw?.order) ? raw.order : []).map((k) => ({ by: str(k?.by, ''), dir: k?.dir === 'desc' ? 'desc' : 'asc' })),
    set: Object.entries(raw?.set && typeof raw.set === 'object' ? raw.set : {}).map(([attr, value]) => ({ attr, value: String(value) })),
  };
}

function importTypes(raw) {
  if (!raw || typeof raw !== 'object') return [];
  return Object.entries(raw).map(([name, decl]) => {
    if (decl?.kind !== 'item') return { name, kind: 'fungible', attributes: [] };
    const attributes = Object.entries(decl.attributes && typeof decl.attributes === 'object' ? decl.attributes : {})
      .map(([attr, a]) => ({
        name: attr,
        type: pick(a?.type, ATTR_TYPES, 'int'),
        values: Array.isArray(a?.values) ? a.values.join(', ') : '',
        default: a?.default === undefined || a?.default === null ? '' : String(a.default),
      }));
    return { name, kind: 'item', attributes };
  });
}

function importNodeData(raw, notes) {
  const kind = raw.kind;
  const d = defaultNodeData(kind);
  const accepted = ACCEPTED[kind];
  for (const key of Object.keys(raw)) {
    if (key === 'id' || key === 'kind' || accepted.includes(key)) continue;
    const fixed = (kind === 'source' && key === 'mode' && raw.mode === 'push')
      || (kind === 'drain' && key === 'mode' && raw.mode === 'pull');
    if (!fixed) notes.push(`Node ${raw.id}: field "${key}" is not edited for a ${kind} and was dropped.`);
  }
  if (kind === 'register') {
    const interactive = raw.expression === undefined && (raw.activation === 'interactive' || raw.initial !== undefined);
    return interactive
      ? { ...d, regMode: 'interactive', initial: int(raw.initial, 0) }
      : { ...d, regMode: 'computed', expression: str(raw.expression, '0') };
  }
  if ('activation' in d) d.activation = pick(raw.activation, ACTIVATIONS, 'passive');
  if ('mode' in d) d.mode = pick(raw.mode, MODES, 'pull');
  if ('how' in d) d.how = pick(raw.how, HOWS, 'any');
  switch (kind) {
    case 'pool': {
      const init = raw.initial && typeof raw.initial === 'object' ? raw.initial : {};
      d.initial = Object.entries(init).map(([type, held]) => (Array.isArray(held)
        ? {
          type,
          amount: held.length,
          items: held.map((it) => ({ id: str(it?.id, ''), attrs: { ...(it?.attrs && typeof it.attrs === 'object' ? it.attrs : {}) } })),
        }
        : { type, amount: int(held, 0) }));
      d.max = Number.isInteger(raw.max) ? raw.max : null;
      break;
    }
    case 'gate': d.distribution = pick(raw.distribution, DISTRIBUTIONS, 'deterministic'); break;
    case 'delay': d.delay = str(raw.delay, '1'); break;
    case 'trader': {
      const legs = Array.isArray(raw.legs) ? raw.legs : [];
      d.legs = [0, 1].map((i) => ({
        from: str(legs[i]?.from, ''), to: str(legs[i]?.to, ''),
        type: str(legs[i]?.type, '_'), rate: str(legs[i]?.rate, '1'), ...importSelection(legs[i]),
      }));
      if (legs.length !== 2) notes.push(`Trader ${raw.id}: expected two legs, found ${legs.length}.`);
      break;
    }
    case 'end': d.condition = str(raw.condition, '0'); break;
    case 'assertion':
      d.condition = str(raw.condition, '1');
      d.message = str(raw.message, '');
      break;
    default: break;
  }
  return d;
}

function importEdgeData(raw) {
  if (raw.kind === 'resource') return { kind: 'resource', type: str(raw.type, '_'), rate: str(raw.rate, '1'), ...importSelection(raw) };
  if (raw.kind === 'activator') return { kind: 'activator', condition: str(raw.condition, '1') };
  return { kind: 'trigger' };
}

/**
 * Turn a project file or a bare diagram into editor state. Throws an Error with a sentence when the
 * input is not recognisable at all; smaller problems come back as `notes`.
 */
export function importProject(input) {
  if (!input || typeof input !== 'object') throw new Error('The file does not hold a JSON object.');
  let diagram = input;
  let layout = null;
  const extras = {};
  if (input.format === 'mekhane-project') {
    if (input.version !== 1) throw new Error(`Project file version ${input.version} is not supported; this editor reads version 1.`);
    diagram = input.diagram;
    layout = input.layout && typeof input.layout === 'object' ? input.layout : {};
    for (const [k, v] of Object.entries(input)) if (!['format', 'version', 'diagram', 'layout'].includes(k)) extras[k] = v;
  }
  if (!diagram || typeof diagram !== 'object' || !Array.isArray(diagram.nodes)) {
    throw new Error('Neither a mekhane project file nor a diagram: no "nodes" list found.');
  }
  const notes = [];
  if (diagram.schema_version !== undefined && !SCHEMA_VERSIONS.includes(diagram.schema_version)) {
    notes.push(`The diagram declares schema version ${diagram.schema_version}; this editor reads ${SCHEMA_VERSIONS.join(' and ')}.`);
  }
  const nodes = [];
  for (const raw of diagram.nodes) {
    if (!raw || !NODE_KINDS.includes(raw.kind)) {
      notes.push(`Node ${raw?.id ?? '?'} has unknown kind "${raw?.kind}" and was skipped.`);
      continue;
    }
    nodes.push({ id: String(raw.id ?? ''), type: raw.kind, position: { x: 0, y: 0 }, data: importNodeData(raw, notes) });
  }
  const edges = [];
  for (const raw of Array.isArray(diagram.connections) ? diagram.connections : []) {
    if (!raw || !CONNECTION_KINDS.includes(raw.kind)) {
      notes.push(`Connection ${raw?.id ?? '?'} has unknown kind "${raw?.kind}" and was skipped.`);
      continue;
    }
    edges.push({ id: String(raw.id ?? ''), source: String(raw.from ?? ''), target: String(raw.to ?? ''), type: 'mk', data: importEdgeData(raw) });
  }
  const known = new Set(nodes.map((n) => n.id));
  const dangling = edges.filter((e) => !known.has(e.source) || !known.has(e.target));
  for (const e of dangling) notes.push(`Connection ${e.id} names a node that does not exist (${e.source} to ${e.target}) and was skipped.`);
  const kept = edges.filter((e) => known.has(e.source) && known.has(e.target));

  const auto = autoLayout(nodes, kept);
  let placedAuto = 0;
  for (const n of nodes) {
    const p = layout?.[n.id];
    if (p && Number.isFinite(p.x) && Number.isFinite(p.y)) n.position = { x: p.x, y: p.y };
    else { n.position = auto[n.id]; placedAuto += 1; }
  }
  if (layout && placedAuto) notes.push(`${placedAuto} node(s) had no position in the layout and were placed automatically.`);

  const params = diagram.params && typeof diagram.params === 'object'
    ? Object.entries(diagram.params).map(([name, value]) => ({ name, value: int(value, 0) }))
    : [];
  return {
    diagramId: String(diagram.id ?? 'untitled'),
    resolution: pick(diagram.resolution, RESOLUTIONS, 'mm'),
    schemaVersion: diagram.schema_version === '0.2' ? '0.2' : '0.1',
    types: importTypes(diagram.types),
    itemsMode: pick(diagram.items, ITEMS_MODES, 'tracked'),
    params,
    nodes,
    edges: kept,
    extras,
    notes,
  };
}

// ---------------------------------------------------------------- layout

const LAYER_GAP = 190;
const ROW_GAP = 130;

/**
 * A simple layered layout: nodes are ranked by the longest path along resource connections (and
 * trader legs, through the trader), cycles broken by depth-first search in id order. Nodes with no
 * resource connections go in a row underneath.
 */
export function autoLayout(nodes, edges) {
  const ids = nodes.map((n) => n.id).sort();
  const out = new Map(ids.map((id) => [id, []]));
  const link = (a, b) => { if (out.has(a) && out.has(b) && a !== b) out.get(a).push(b); };
  for (const e of edges) if (e.data.kind === 'resource') link(e.source, e.target);
  for (const n of nodes) {
    if (n.type !== 'trader') continue;
    for (const l of n.data.legs) { link(l.from, n.id); link(n.id, l.to); }
  }
  for (const list of out.values()) list.sort();

  const connected = new Set();
  for (const [a, list] of out) for (const b of list) { connected.add(a); connected.add(b); }

  // Break cycles: keep only edges that are not back edges of a DFS in id order, roots first.
  const indeg = new Map(ids.map((id) => [id, 0]));
  for (const list of out.values()) for (const b of list) indeg.set(b, indeg.get(b) + 1);
  const order = [...ids.filter((id) => indeg.get(id) === 0), ...ids.filter((id) => indeg.get(id) > 0)];
  const colour = new Map();
  const dag = new Map(ids.map((id) => [id, []]));
  const visit = (start) => {
    const stack = [[start, 0]];
    colour.set(start, 1);
    while (stack.length) {
      const top = stack[stack.length - 1];
      const [v, i] = top;
      const list = out.get(v);
      if (i >= list.length) { colour.set(v, 2); stack.pop(); continue; }
      top[1] += 1;
      const w = list[i];
      const c = colour.get(w) || 0;
      if (c === 1) continue; // back edge
      dag.get(v).push(w);
      if (c === 0) { colour.set(w, 1); stack.push([w, 0]); }
    }
  };
  for (const id of order) if (!colour.get(id)) visit(id);

  // Longest-path ranks over the DAG, Kahn order.
  const rank = new Map(ids.map((id) => [id, 0]));
  const deg = new Map(ids.map((id) => [id, 0]));
  for (const list of dag.values()) for (const b of list) deg.set(b, deg.get(b) + 1);
  const queue = ids.filter((id) => deg.get(id) === 0);
  while (queue.length) {
    const v = queue.shift();
    for (const w of dag.get(v)) {
      rank.set(w, Math.max(rank.get(w), rank.get(v) + 1));
      deg.set(w, deg.get(w) - 1);
      if (deg.get(w) === 0) queue.push(w);
    }
  }

  const layers = [];
  for (const id of ids) {
    if (!connected.has(id)) continue;
    const r = rank.get(id);
    (layers[r] ||= []).push(id);
  }
  const pos = {};
  const preds = new Map(ids.map((id) => [id, []]));
  for (const [a, list] of dag) for (const b of list) preds.get(b).push(a);
  let maxY = 0;
  layers.forEach((layer, r) => {
    if (!layer) return;
    if (r > 0) {
      const bary = (id) => {
        const ys = preds.get(id).map((p) => pos[p]?.y).filter((y) => y !== undefined);
        return ys.length ? ys.reduce((a, b) => a + b, 0) / ys.length : 0;
      };
      layer.sort((a, b) => bary(a) - bary(b) || (a < b ? -1 : 1));
    }
    layer.forEach((id, i) => {
      const y = (i - (layer.length - 1) / 2) * ROW_GAP;
      pos[id] = { x: r * LAYER_GAP, y };
      maxY = Math.max(maxY, y);
    });
  });
  const loose = ids.filter((id) => !connected.has(id));
  const rowY = connected.size ? maxY + ROW_GAP * 1.3 : 0;
  loose.forEach((id, i) => { pos[id] = { x: i * 150, y: rowY }; });
  return pos;
}

// ---------------------------------------------------------------- helpers

export function poolTotal(amounts) {
  if (!amounts) return 0;
  let t = 0;
  for (const v of Object.values(amounts)) t += v;
  return t;
}

export function initialTotal(node) {
  return node.data.initial.reduce((a, r) => a + (Array.isArray(r.items) ? r.items.length : r.amount), 0);
}

/** The declared item type of that name, or undefined: a type that is not declared is fungible. */
export const itemTypeOf = (types, name) => (types || []).find((t) => t.name === name && t.kind === 'item');

export function isInteractive(node) {
  return node && node.type !== 'register' && HAS_ACTIVATION.has(node.type) && node.data.activation === 'interactive';
}
