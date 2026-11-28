// Map an error location from the service onto the node or connection it names.
//
// Locations look like "nodes[2].rate", "connections.r_1", "nodes.3.initial" or "params.speed".
// Matching is loose: an index after "nodes" or "connections" is resolved against the diagram that was
// sent, and any token that equals a node or connection id counts. As a last resort, ids quoted in the
// message are tried.

export function locate(loc, msg, diagram) {
  const nodes = diagram?.nodes || [];
  const conns = diagram?.connections || [];
  const nodeIds = new Set(nodes.map((n) => n.id));
  const connIds = new Set(conns.map((c) => c.id));
  const tokens = String(loc || '').split(/[\s.[\]/:'"()]+/).filter(Boolean);

  for (let i = 0; i < tokens.length; i += 1) {
    const t = tokens[i];
    const next = tokens[i + 1];
    if ((t === 'nodes' || t === 'connections') && next !== undefined) {
      const list = t === 'nodes' ? nodes : conns;
      const byIndex = /^\d+$/.test(next) ? list[Number(next)]?.id : null;
      const id = byIndex || (list.some((x) => x.id === next) ? next : null);
      if (id) return { kind: t === 'nodes' ? 'node' : 'edge', id };
    }
    if (t === 'params' && next !== undefined) return { kind: 'param', id: next };
  }
  for (const t of tokens) {
    if (nodeIds.has(t)) return { kind: 'node', id: t };
    if (connIds.has(t)) return { kind: 'edge', id: t };
  }
  const quoted = String(msg || '').match(/['"`]([a-z][a-z0-9_]*)['"`]/g) || [];
  for (const q of quoted) {
    const id = q.slice(1, -1);
    if (nodeIds.has(id)) return { kind: 'node', id };
    if (connIds.has(id)) return { kind: 'edge', id };
  }
  return null;
}

export function locateAll(errors, diagram) {
  return errors.map((e) => ({ ...e, target: locate(e.loc, e.msg, diagram) }));
}
