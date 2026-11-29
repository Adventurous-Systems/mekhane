// Items in a run (docs/semantics.md, section 16.11).
//
// Every `state` event of a tracked run lists where each item is: `held` gives, for each pool and item
// type, the ids in pool order, and `queued` the ids waiting in each delay. Attributes are listed once,
// in the initial state event, and change only through the `set` values of the `flow` events that name
// an item. This module rebuilds an item's record at any step from those two.

const ORIGINS = new Set(['pool', 'source', 'delay']);
const MAKERS = new Set(['source', 'converter']);

/** Does this run list items at all? */
export const tracksItems = (history) => !!history?.length && history[0].held !== undefined;

/**
 * The flows of one step that name `id`, in the order of the item's path: out of the node that held
 * it (or made it), through a converter and any gates, to where it came to rest. Events are not always
 * in that order, because a flow event stands where its connection first moved.
 */
function pathOf(flows, kinds) {
  if (flows.length < 2) return flows;
  const left = [...flows];
  const start = left.findIndex((f) => ORIGINS.has(kinds[f.from]));
  const path = left.splice(start < 0 ? 0 : start, 1);
  while (left.length) {
    const at = path[path.length - 1].to;
    const next = left.findIndex((f) => f.from === at);
    path.push(...left.splice(next < 0 ? 0 : next, 1));
  }
  return path;
}

/**
 * Every live item after the step at `index` of the history: id -> {type, attrs}. `kinds` maps node
 * ids to their kinds. Returns null for a run that lists no items.
 */
export function itemsAt(history, eventsByStep, index, kinds) {
  if (!tracksItems(history)) return null;
  const records = new Map();
  for (const [id, r] of Object.entries(history[0].items || {})) records.set(id, { type: r.type, attrs: { ...r.attrs } });
  for (let i = 1; i <= index && i < history.length; i += 1) {
    const h = history[i];
    const byItem = new Map();
    for (const e of eventsByStep[h.step] || []) {
      if (e.kind !== 'flow' || !Array.isArray(e.items)) continue;
      for (const id of e.items) {
        if (!byItem.has(id)) byItem.set(id, []);
        byItem.get(id).push(e);
      }
    }
    for (const [id, flows] of byItem) {
      let record = records.get(id);
      for (const f of pathOf(flows, kinds)) {
        // A flow that creates items, or carries one out of a converter, gives the whole record.
        if (MAKERS.has(kinds[f.from]) || !record) record = { type: f.type, attrs: { ...(f.set || {}) } };
        else if (f.set) record = { type: record.type, attrs: { ...record.attrs, ...f.set } };
      }
      records.set(id, record);
    }
    const live = new Set();
    for (const row of Object.values(h.held || {})) for (const ids of Object.values(row)) for (const id of ids) live.add(id);
    for (const ids of Object.values(h.queued || {})) for (const id of ids) live.add(id);
    for (const id of [...records.keys()]) if (!live.has(id)) records.delete(id);
  }
  return records;
}

/** A short list of ids for one line of text: the first few, then how many more. */
export function listIds(ids, max = 6) {
  if (!Array.isArray(ids) || !ids.length) return '';
  const shown = ids.slice(0, max).join(', ');
  return ids.length > max ? `${shown} and ${ids.length - max} more` : shown;
}
