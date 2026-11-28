import { useCallback, useEffect, useMemo, useRef } from 'react';
import {
  ReactFlow, Background, BackgroundVariant, Controls, Panel, ConnectionMode, MarkerType,
  useReactFlow, useNodesInitialized,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import useDiagramStore from '../../stores/diagramStore';
import useRunStore from '../../stores/runStore';
import useReplayStore, { replayActive } from '../../stores/replayStore';
import { isInteractive } from '../../lib/model';
import { nodeTypes } from './nodes';
import { edgeTypes } from './edges';
import './Canvas.css';

export const KIND_COLOURS = {
  resource: '#4a5563',
  trigger: '#6a4ce2',
  activator: '#00866f',
  leg: '#9aa5b1',
  selected: '#257de0',
  error: '#dc3c3d',
};

const PARALLEL_GAP = 34;

/**
 * Add what the canvas needs and the store does not keep: sideways offsets for parallel connections,
 * arrow markers, and decorative edges for trader legs.
 */
function decorate(edges, nodes, errorTargets) {
  const groups = new Map();
  for (const e of edges) {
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
      const canonical = e.source < e.target;
      const o = (i - (sorted.length - 1) / 2) * PARALLEL_GAP;
      offsets[e.id] = canonical ? o : -o;
    });
  }
  const out = edges.map((e) => {
    const colour = errorTargets[`edge:${e.id}`] ? KIND_COLOURS.error : e.selected ? KIND_COLOURS.selected : KIND_COLOURS[e.data.kind];
    return {
      ...e,
      data: { ...e.data, offset: offsets[e.id] || 0 },
      markerEnd: { type: MarkerType.ArrowClosed, width: 15, height: 15, color: colour, markerUnits: 'userSpaceOnUse' },
    };
  });
  const exists = new Set(nodes.map((n) => n.id));
  for (const n of nodes) {
    if (n.type !== 'trader') continue;
    n.data.legs.forEach((leg, i) => {
      const base = { type: 'leg', selectable: false, focusable: false, deletable: false, className: 'mk-leg', zIndex: -1 };
      const text = `leg ${i + 1}: ${leg.rate}${leg.type && leg.type !== '_' ? ` ${leg.type}` : ''}`;
      const flowKey = `${n.id}[${i}]`;
      const marker = { type: MarkerType.ArrowClosed, width: 12, height: 12, color: KIND_COLOURS.leg, markerUnits: 'userSpaceOnUse' };
      const off = i === 0 ? 14 : -14;
      if (exists.has(leg.from) && leg.from !== n.id) out.push({ ...base, id: `leg:${n.id}:${i}:in`, source: leg.from, target: n.id, markerEnd: marker, data: { text, flowKey, offset: off } });
      if (exists.has(leg.to) && leg.to !== n.id) out.push({ ...base, id: `leg:${n.id}:${i}:out`, source: n.id, target: leg.to, markerEnd: marker, data: { flowKey, offset: off } });
    });
  }
  return out;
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

  const flowEdges = useMemo(() => decorate(edges, nodes, errorTargets), [edges, nodes, errorTargets]);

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
