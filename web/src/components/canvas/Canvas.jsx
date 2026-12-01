import { useCallback, useEffect, useMemo, useRef } from 'react';
import {
  ReactFlow, Background, BackgroundVariant, Controls, Panel, ConnectionMode, MarkerType,
  useReactFlow, useNodesInitialized,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import useDiagramStore from '../../stores/diagramStore';
import useRunStore from '../../stores/runStore';
import useReplayStore, { replayActive } from '../../stores/replayStore';
import useViewStore from '../../stores/viewStore';
import { isInteractive } from '../../lib/model';
import { colourOf, typeColours, typeNamesKey } from '../../lib/display';
import { SHAPE_SIZE } from '../shapes';
import { nodeTypes } from './nodes';
import { edgeTypes, sidesOf } from './edges';
import './Canvas.css';

export const KIND_COLOURS = {
  resource: '#4a5563',
  trigger: '#6a4ce2',
  activator: '#00866f',
  selected: '#257de0',
  error: '#dc3c3d',
  reads: '#8a939d',
};

// Drawing order, back to front: reads, then triggers and activators, then trader legs, then resource
// connections; nodes and labels sit above them all. A selected connection comes to the front.
const LAYER = { reads: -3, trigger: -2, activator: -2, leg: -1, resource: 0, selected: 1 };

const WORD = /(?<![\w$.])[A-Za-z_][A-Za-z0-9_]*/g;

/** The text a node reads other nodes through: a computed register's expression, or a condition. */
function readingText(n) {
  if (n.type === 'register') return n.data.regMode === 'interactive' ? '' : n.data.expression;
  if (n.type === 'end' || n.type === 'assertion') return n.data.condition;
  return '';
}

/**
 * One faint edge for each node a register, end condition or assertion names in its expression, from
 * that node to the reader. Derived for display only; the diagram has no such connection.
 */
function readsOf(nodes) {
  const ids = new Set(nodes.map((n) => n.id));
  const out = [];
  for (const n of nodes) {
    const text = String(readingText(n) || '');
    const named = [...new Set(text.match(WORD) || [])].filter((w) => ids.has(w) && w !== n.id).sort();
    for (const src of named) {
      out.push({
        id: `reads:${src}:${n.id}`, type: 'reads', source: src, target: n.id, className: 'mk-reads',
        selectable: false, focusable: false, deletable: false, zIndex: LAYER.reads, data: { offset: 0 },
        markerEnd: { type: MarkerType.ArrowClosed, width: 10, height: 10, color: KIND_COLOURS.reads, markerUnits: 'userSpaceOnUse' },
      });
    }
  }
  // Two nodes that read each other bow apart.
  const keys = new Set(out.map((e) => `${e.source}|${e.target}`));
  for (const e of out) if (keys.has(`${e.target}|${e.source}`)) e.data.offset = e.source < e.target ? 12 : -12;
  return out;
}

const PARALLEL_GAP = 34; // curved routing: how far apart parallel connections bow
const PORT_GAP = 16; // right-angled routing: spacing of connection ends that share a side of a shape

/** Where a node's shape is centred on the canvas, from the node as the store keeps it. */
function centre(n) {
  return { x: n.position.x + (n.measured?.width ?? 88) / 2, y: n.position.y + SHAPE_SIZE / 2 };
}

/**
 * Sideways offsets for parallel connections between the same two nodes (connections and trader
 * legs alike), signed so that a connection drawn the other way still lands on its own side.
 */
function pairOffsets(all) {
  const groups = new Map();
  for (const e of all) {
    const key = e.source < e.target ? `${e.source}|${e.target}` : `${e.target}|${e.source}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(e);
  }
  const offsets = {};
  for (const list of groups.values()) {
    if (list.length < 2 && list[0].source !== list[0].target) continue;
    const sorted = [...list].sort((a, b) => (a.id < b.id ? -1 : 1));
    sorted.forEach((e, i) => {
      if (e.source === e.target) { offsets[e.id] = i * 22; return; }
      const o = (i - (sorted.length - 1) / 2) * PARALLEL_GAP;
      offsets[e.id] = e.source < e.target ? o : -o;
    });
  }
  return offsets;
}

/**
 * Right-angled routing: every end that meets a side of a shape gets its own slot along that side,
 * ordered by where the other end lies, so connections into one side neither coincide nor cross there.
 */
function portShifts(all, centres, offsets) {
  const bySide = new Map();
  for (const e of all) {
    if (e.source === e.target) continue;
    const a = centres[e.source];
    const b = centres[e.target];
    if (!a || !b) continue;
    const [fromSide, toSide] = sidesOf(a, b);
    // The same sideways displacement as a curve would get, so parallel pairs keep their order at both ends.
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const len = Math.hypot(dx, dy) || 1;
    const o = offsets[e.id] || 0;
    const disp = { x: (-dy / len) * o, y: (dx / len) * o };
    for (const [node, side, other] of [[e.source, fromSide, b], [e.target, toSide, a]]) {
      const key = `${node}|${side}`;
      if (!bySide.has(key)) bySide.set(key, []);
      const horizontalSide = side === 'left' || side === 'right';
      bySide.get(key).push({
        id: e.id,
        end: node === e.source ? 'source' : 'target',
        order: horizontalSide ? other.y : other.x,
        tie: horizontalSide ? disp.y : disp.x,
      });
    }
  }
  const ports = {};
  for (const list of bySide.values()) {
    list.sort((p, q) => p.order - q.order || p.tie - q.tie || (p.id < q.id ? -1 : p.id > q.id ? 1 : 0));
    list.forEach((p, i) => {
      if (!ports[p.id]) ports[p.id] = { source: 0, target: 0 };
      ports[p.id][p.end] = (i - (list.length - 1) / 2) * PORT_GAP;
    });
  }
  // Two nodes level with each other (or one above the other) are joined by a straight line: both
  // ends take the mean of their slots, so the line has no jog where the slots on its sides differ.
  for (const e of all) {
    const p = ports[e.id];
    const a = centres[e.source];
    const b = centres[e.target];
    if (!p || !a || !b) continue;
    const [fromSide] = sidesOf(a, b);
    const level = fromSide === 'left' || fromSide === 'right' ? Math.abs(a.y - b.y) < 1 : Math.abs(a.x - b.x) < 1;
    if (level) { const m = (p.source + p.target) / 2; p.source = m; p.target = m; }
  }
  return ports;
}

/**
 * Add what the canvas needs and the store does not keep: colours by resource type, sideways offsets
 * and port slots that keep connections apart, arrow markers, and decorative edges for trader legs.
 */
function decorate(edges, nodes, errorTargets, colours, showReads) {
  const exists = new Set(nodes.map((n) => n.id));
  const legs = [];
  for (const n of nodes) {
    if (n.type !== 'trader') continue;
    n.data.legs.forEach((leg, i) => {
      const colour = colourOf(colours, leg.type);
      const base = { type: 'leg', selectable: false, focusable: false, deletable: false, className: 'mk-leg', zIndex: LAYER.leg };
      const marker = { type: MarkerType.ArrowClosed, width: 13, height: 13, color: colour, markerUnits: 'userSpaceOnUse' };
      const data = { leg, index: i, trader: n.id, flowKey: `${n.id}[${i}]`, colour };
      const hasIn = exists.has(leg.from) && leg.from !== n.id;
      const hasOut = exists.has(leg.to) && leg.to !== n.id;
      if (hasIn) legs.push({ ...base, id: `leg:${n.id}:${i}:in`, source: leg.from, target: n.id, markerEnd: marker, data: { ...data, labelled: true } });
      if (hasOut) legs.push({ ...base, id: `leg:${n.id}:${i}:out`, source: n.id, target: leg.to, markerEnd: marker, data: { ...data, labelled: !hasIn } });
    });
  }
  const all = [...edges, ...legs];
  const offsets = pairOffsets(all);
  const centres = {};
  for (const n of nodes) centres[n.id] = centre(n);
  const ports = portShifts(all, centres, offsets);

  const out = edges.map((e) => {
    const kindColour = e.data.kind === 'resource' ? colourOf(colours, e.data.type) : KIND_COLOURS[e.data.kind];
    const colour = errorTargets[`edge:${e.id}`] ? KIND_COLOURS.error : e.selected ? KIND_COLOURS.selected : kindColour;
    return {
      ...e,
      zIndex: e.selected ? LAYER.selected : LAYER[e.data.kind] ?? 0,
      data: { ...e.data, offset: offsets[e.id] || 0, ports: ports[e.id], colour: kindColour },
      markerEnd: { type: MarkerType.ArrowClosed, width: 15, height: 15, color: colour, markerUnits: 'userSpaceOnUse' },
    };
  });
  for (const l of legs) out.push({ ...l, data: { ...l.data, offset: offsets[l.id] || 0, ports: ports[l.id] } });
  if (showReads) out.push(...readsOf(nodes));
  return out;
}

/** The resource types on the canvas, each with its colour, and the choice of how lines are drawn. */
function Legend({ colours, typeKey, readOnly }) {
  const routing = useViewStore((s) => s.routing);
  const setRouting = useViewStore((s) => s.setRouting);
  const showReads = useViewStore((s) => s.showReads);
  const setShowReads = useViewStore((s) => s.setShowReads);
  const names = typeKey ? typeKey.split(' ') : [];
  return (
    <Panel position="top-right" className="canvas-legend" data-testid="canvas-legend">
      <div className="seg seg--small" role="group" aria-label="How connections are drawn">
        <button type="button" className={`seg__btn ${routing === 'step' ? 'seg__btn--on' : ''}`} aria-pressed={routing === 'step'}
                onClick={() => setRouting('step')} data-testid="routing-step" title="Draw connections with right angles">Right-angled</button>
        <button type="button" className={`seg__btn ${routing === 'curved' ? 'seg__btn--on' : ''}`} aria-pressed={routing === 'curved'}
                onClick={() => setRouting('curved')} data-testid="routing-curved" title="Draw connections as direct curves">Curved</button>
      </div>
      {names.length > 0 && (
        <ul className="canvas-legend__types" aria-label="Resource types">
          {names.map((t) => (
            <li key={t} className="canvas-legend__item" data-testid={`legend-type-${t}`}>
              <svg width="18" height="6" aria-hidden="true"><line x1="1" y1="3" x2="17" y2="3" stroke={colours[t]} strokeWidth="3" strokeLinecap="round" /></svg>
              <span className="mono" style={{ color: colours[t] }}>{t}</span>
            </li>
          ))}
        </ul>
      )}
      <ul className="canvas-legend__types canvas-legend__kinds" aria-label="Connection kinds">
        {readOnly && ['trigger', 'activator'].map((k) => (
          <li key={k} className="canvas-legend__item">
            <svg width="18" height="6" aria-hidden="true">
              <line x1="1" y1="3" x2="17" y2="3" stroke={KIND_COLOURS[k]} strokeWidth="2" strokeLinecap="round"
                    strokeDasharray={k === 'trigger' ? '5 3' : '1.5 3.5'} />
            </svg>
            <span>{k}</span>
          </li>
        ))}
        <li className="canvas-legend__item">
          <label className="canvas-legend__toggle" title="Faint dashed lines from each node that a register, end condition or assertion reads">
            <input type="checkbox" checked={showReads} onChange={(e) => setShowReads(e.target.checked)} data-testid="show-reads" />
            <svg width="18" height="6" aria-hidden="true">
              <line x1="1" y1="3" x2="17" y2="3" stroke={KIND_COLOURS.reads} strokeWidth="1.25" strokeDasharray="3 2.5" />
            </svg>
            <span>reads</span>
          </label>
        </li>
      </ul>
    </Panel>
  );
}

export default function Canvas() {
  const nodes = useDiagramStore((s) => s.nodes);
  const edges = useDiagramStore((s) => s.edges);
  const errorTargets = useDiagramStore((s) => s.errorTargets);
  const onNodesChange = useDiagramStore((s) => s.onNodesChange);
  const onEdgesChange = useDiagramStore((s) => s.onEdgesChange);
  const onConnect = useDiagramStore((s) => s.onConnect);
  const setSelectionFromFlow = useDiagramStore((s) => s.setSelectionFromFlow);
  const connectKind = useDiagramStore((s) => s.connectKind);
  const setConnectKind = useDiagramStore((s) => s.setConnectKind);
  const addNode = useDiagramStore((s) => s.addNode);
  const layoutVersion = useDiagramStore((s) => s.layoutVersion);
  const live = useRunStore((s) => !!s.state && !s.ended);
  const toggleClick = useRunStore((s) => s.toggleClick);
  // Replay mode shows the recorded project read-only: nothing can be moved, connected or deleted.
  const readOnly = useReplayStore(replayActive);
  const { screenToFlowPosition, fitView } = useReactFlow();

  const typeKey = useDiagramStore(typeNamesKey);
  const colours = useMemo(() => typeColours(typeKey), [typeKey]);
  const showReads = useViewStore((s) => s.showReads);
  const flowEdges = useMemo(() => decorate(edges, nodes, errorTargets, colours, showReads), [edges, nodes, errorTargets, colours, showReads]);

  // Fit once per loaded diagram, after xyflow has measured the new nodes.
  const nodesInitialized = useNodesInitialized();
  const fitted = useRef(-1);
  useEffect(() => {
    if (!nodesInitialized || fitted.current === layoutVersion) return;
    fitted.current = layoutVersion;
    if (nodes.length) fitView({ padding: 0.25, maxZoom: 1.25, duration: 0 });
  }, [layoutVersion, nodesInitialized, nodes.length, fitView]);

  const onNodeClick = useCallback((_e, node) => {
    if (live && isInteractive(node)) toggleClick(node.id);
  }, [live, toggleClick]);

  const onDragOver = useCallback((e) => {
    if (!readOnly && e.dataTransfer.types.includes('application/x-mekhane-kind')) {
      e.preventDefault();
      e.dataTransfer.dropEffect = 'copy';
    }
  }, [readOnly]);
  const onDrop = useCallback((e) => {
    const kind = e.dataTransfer.getData('application/x-mekhane-kind');
    if (!kind || readOnly) return;
    e.preventDefault();
    const p = screenToFlowPosition({ x: e.clientX, y: e.clientY });
    addNode(kind, { x: p.x - 44, y: p.y - 28 });
  }, [screenToFlowPosition, addNode, readOnly]);

  return (
    <div className={`canvas ${readOnly ? 'canvas--readonly' : ''}`} data-testid="canvas" data-readonly={readOnly ? 'true' : 'false'} onDragOver={onDragOver} onDrop={onDrop}>
      <ReactFlow
        nodes={nodes}
        edges={flowEdges}
        nodeTypes={nodeTypes}
        edgeTypes={edgeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onConnect={readOnly ? undefined : onConnect}
        onSelectionChange={setSelectionFromFlow}
        onNodeClick={readOnly ? undefined : onNodeClick}
        nodesDraggable={!readOnly}
        nodesConnectable={!readOnly}
        elementsSelectable={!readOnly}
        edgesFocusable={!readOnly}
        nodesFocusable={!readOnly}
        connectionMode={ConnectionMode.Loose}
        connectionRadius={36}
        connectionLineStyle={{ stroke: KIND_COLOURS[connectKind], strokeWidth: 1.75, strokeDasharray: connectKind === 'trigger' ? '6 4' : connectKind === 'activator' ? '1.5 4' : undefined }}
        deleteKeyCode={readOnly ? null : ['Backspace', 'Delete']}
        minZoom={0.2}
        maxZoom={2.5}
        fitView
      >
        <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="#cfd5dc" />
        <Controls showInteractive={false} position="bottom-left" />
        <Legend colours={colours} typeKey={typeKey} readOnly={readOnly} />
        {!readOnly && <Panel position="top-center" className="connect-bar" data-testid="connect-kind">
          <span className="connect-bar__label">Connect with</span>
          {['resource', 'trigger', 'activator'].map((k) => (
            <button
              key={k}
              type="button"
              className={`connect-bar__btn ${connectKind === k ? 'connect-bar__btn--on' : ''}`}
              onClick={() => setConnectKind(k)}
              data-testid={`connect-${k}`}
              aria-pressed={connectKind === k}
            >
              <svg width="26" height="8" aria-hidden="true">
                <line x1="1" y1="4" x2="25" y2="4" stroke={KIND_COLOURS[k]} strokeWidth="2"
                      strokeDasharray={k === 'trigger' ? '5 3' : k === 'activator' ? '1.5 3.5' : undefined} strokeLinecap="round" />
              </svg>
              {k}
            </button>
          ))}
        </Panel>}
      </ReactFlow>
      {!nodes.length && !readOnly && (
        <div className="canvas__empty">
          Add nodes from the palette, or open an example. Drag from a node&rsquo;s right-hand handle to another node to connect them.
        </div>
      )}
    </div>
  );
}
