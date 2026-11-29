// What happened in one step, for highlighting: the amount moved per connection, and the nodes that
// fired. The trace has no "fired" event, so a node counts as fired when it raised a trigger, or when it
// took part in a flow and could have been active that step (automatic, start at step 0, clicked,
// triggered by the previous step, or a gate, delay, converter or trader, which only move when active).

import { listIds } from './items';

const ALWAYS_ACTIVE_WHEN_MOVING = new Set(['gate', 'delay', 'converter', 'trader']);

export function activityOf(step, events, prevEvents, inputs, nodesById) {
  const flows = {};
  const fired = {};
  const triggeredNow = new Set();
  for (const e of prevEvents || []) if (e.kind === 'trigger') triggeredNow.add(e.to);
  const clicked = new Set((inputs || []).filter((a) => a.action === 'click').map((a) => a.node));

  const couldFire = (id) => {
    const n = nodesById[id];
    if (!n) return false;
    if (ALWAYS_ACTIVE_WHEN_MOVING.has(n.type)) return true;
    const act = n.data.activation;
    return act === 'automatic' || (act === 'start' && step === 0) || clicked.has(id) || triggeredNow.has(id);
  };

  for (const e of events || []) {
    if (e.kind === 'flow') {
      flows[e.conn] = (flows[e.conn] || 0) + (e.amount || 0);
      const leg = /^(.*)\[(\d)\]$/.exec(e.conn || '');
      if (leg) fired[leg[1]] = true;
      if (couldFire(e.from)) fired[e.from] = true;
      if (couldFire(e.to)) fired[e.to] = true;
    } else if (e.kind === 'trigger') {
      fired[e.from] = true;
    } else if (e.kind === 'loss') {
      fired[e.node] = true;
    }
  }
  return { flows, fired };
}

const named = (e) => (Array.isArray(e.items) && e.items.length ? ` (${listIds(e.items)})` : '');
const setTo = (e) => {
  const pairs = Object.entries(e.set || {});
  return pairs.length ? `; set ${pairs.map(([k, v]) => `${k}=${v}`).join(', ')}` : '';
};

/** One line of text per event, for the event list. */
export function describeEvent(e) {
  switch (e.kind) {
    case 'flow': return `${e.conn}: ${e.amount} ${e.type === '_' ? '' : `${e.type} `}from ${e.from} to ${e.to}${named(e)}${setTo(e)}`;
    case 'loss': return `${e.node} lost ${e.amount}${e.type === '_' ? '' : ` ${e.type}`}${named(e)}`;
    case 'trigger': return `${e.conn}: ${e.from} triggers ${e.to} next step`;
    case 'violation': return `${e.source}: ${e.message}`;
    case 'end': return `ended by ${e.source}`;
    case 'state': return 'state recorded';
    default: return JSON.stringify(e);
  }
}
