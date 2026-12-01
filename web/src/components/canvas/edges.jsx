import { memo } from 'react';
import { EdgeLabelRenderer, Position, getSmoothStepPath, useInternalNode } from '@xyflow/react';
import useRunStore from '../../stores/runStore';
import useDiagramStore from '../../stores/diagramStore';
import useReplayStore, { replayActive } from '../../stores/replayStore';
import useViewStore from '../../stores/viewStore';
import { SHAPE_SIZE } from '../shapes';
import { compactNumber, exactNumber, shortExpression } from '../../lib/display';

export const RADIUS = 31; // distance from a shape's centre at which an edge starts or ends
const MAX_PORT_SHIFT = 24; // how far along a shape's side an end may slide, so it stays on the shape

export function centreOf(node) {
  const w = node.measured?.width ?? 88;
  const p = node.internals?.positionAbsolute ?? node.position;
  return { x: p.x + w / 2, y: p.y + SHAPE_SIZE / 2 };
}

function toward(from, to, r) {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const len = Math.hypot(dx, dy) || 1;
  return { x: from.x + (dx / len) * r, y: from.y + (dy / len) * r };
}

/** The side of the source shape a right-angled connection leaves by, and the side of the target it enters. */
export function sidesOf(a, b) {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  if (Math.abs(dx) >= Math.abs(dy)) return dx >= 0 ? ['right', 'left'] : ['left', 'right'];
  return dy >= 0 ? ['bottom', 'top'] : ['top', 'bottom'];
}

const POSITION = { right: Position.Right, left: Position.Left, top: Position.Top, bottom: Position.Bottom };

/** A point on the shape's outline on `side`, slid `shift` along that side. */
function port(c, side, shift, r) {
  const s = Math.max(-MAX_PORT_SHIFT, Math.min(MAX_PORT_SHIFT, shift || 0));
  const along = Math.sqrt(Math.max(r * r - s * s, 0));
  switch (side) {
    case 'right': return { x: c.x + along, y: c.y + s };
    case 'left': return { x: c.x - along, y: c.y + s };
    case 'bottom': return { x: c.x + s, y: c.y + along };
    default: return { x: c.x + s, y: c.y - along };
  }
}

function loop(a, offset) {
  const h = 70 + Math.abs(offset);
  return {
    d: `M ${a.x - 13} ${a.y - 27} C ${a.x - 48} ${a.y - h}, ${a.x + 48} ${a.y - h}, ${a.x + 13} ${a.y - 27}`,
    label: { x: a.x, y: a.y - h * 0.78 },
  };
}

/**
 * A quadratic curve between two shape centres, bowed sideways by `offset` so parallel connections
 * between the same two nodes stay apart.
 */
function curved(a, b, offset) {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const len = Math.hypot(dx, dy) || 1;
  const nx = -dy / len;
  const ny = dx / len;
  const c = { x: (a.x + b.x) / 2 + nx * offset * 2, y: (a.y + b.y) / 2 + ny * offset * 2 };
  const s = toward(a, c, RADIUS);
  const e = toward(b, c, RADIUS + 1);
  return {
    d: `M ${s.x} ${s.y} Q ${c.x} ${c.y} ${e.x} ${e.y}`,
    label: { x: 0.25 * s.x + 0.5 * c.x + 0.25 * e.x, y: 0.25 * s.y + 0.5 * c.y + 0.25 * e.y },
  };
}

/**
 * A right-angled path from a side of one shape to a side of the other. Each end slides along its
 * side by the shift the canvas gave it, so connections that share a side, or a pair of nodes, run apart.
 */
function stepped(a, b, ports) {
  const [fromSide, toSide] = sidesOf(a, b);
  const s = port(a, fromSide, ports?.source, RADIUS);
  const t = port(b, toSide, ports?.target, RADIUS + 1);
  const [d, lx, ly] = getSmoothStepPath({
    sourceX: s.x, sourceY: s.y, sourcePosition: POSITION[fromSide],
    targetX: t.x, targetY: t.y, targetPosition: POSITION[toSide],
    borderRadius: 8, offset: 14,
  });
  return { d, label: { x: lx, y: ly } };
}

function geometry(ends, data, sameNode, routing) {
  const [a, b] = ends;
  if (sameNode) return loop(a, data?.offset || 0);
  if (routing === 'step') return stepped(a, b, data?.ports);
  return curved(a, b, data?.offset || 0);
}

function useEnds(source, target) {
  const s = useInternalNode(source);
  const t = useInternalNode(target);
  if (!s || !t || !s.internals?.positionAbsolute || !t.internals?.positionAbsolute) return null;
  return [centreOf(s), centreOf(t)];
}

/** The amount a connection or leg moved in the step on show, compact, with the exact value on hover. */
function Moved({ amount, flashKey, testid }) {
  return (
    <span key={flashKey} className={`mk-edge-label__moved ${amount > 0 ? 'mk-edge-label__moved--yes' : ''}`} data-testid={testid}
          title={`moved ${exactNumber(amount || 0)}`}>
      {compactNumber(amount || 0)}
    </span>
  );
}

/** A resource type, in its colour, on a connection or leg label. */
function TypeTag({ type, colour }) {
  if (!type || type === '_') return null;
  return <span className="mk-edge-label__type" style={{ color: colour }}>{type}</span>;
}

export const MkEdge = memo(function MkEdge({ id, source, target, data, selected, markerEnd }) {
  const ends = useEnds(source, target);
  const routing = useViewStore((s) => s.routing);
  const moved = useRunStore((s) => s.display?.flows?.[id]);
  const afterStep = useRunStore((s) => (s.display ? s.display.step >= 0 : false));
  const flashKey = useRunStore((s) => s.display?.step);
  const error = useDiagramStore((s) => !!s.errorTargets[`edge:${id}`]);
  const select = useDiagramStore((s) => s.select);
  const readOnly = useReplayStore(replayActive);
  if (!ends) return null;
  const { d, label } = geometry(ends, data, source === target, routing);
  const kind = data?.kind || 'resource';
  const cls = ['mk-edge', `mk-edge--${kind}`];
  if (selected) cls.push('mk-edge--selected');
  if (error) cls.push('mk-edge--error');
  if (moved > 0) cls.push('mk-edge--moved');
  const style = kind === 'resource' ? { '--edge': data.colour } : undefined;

  // The canvas shows a short form; the full expression is in the title and the inspector.
  let short = null;
  let title = `${id}: ${source} → ${target}`;
  if (kind === 'resource') {
    short = shortExpression(data.rate);
    title += `\nrate ${data.rate}${data.type && data.type !== '_' ? ` ${data.type}` : ''}`;
    if (afterStep) title += `\nmoved ${exactNumber(moved || 0)}`;
  } else if (kind === 'activator') {
    short = shortExpression(data.condition);
    title += `\nactive while ${data.condition}`;
  } else {
    title += '\ntrigger';
  }
  const showLabel = short !== null || (kind === 'resource' && afterStep);

  return (
    <>
      <path className="react-flow__edge-interaction" d={d} fill="none" strokeOpacity={0} strokeWidth={18}><title>{title}</title></path>
      <path className="mk-edge-casing" d={d} fill="none" />
      <path key={moved > 0 ? flashKey : 'still'} className={cls.join(' ')} style={style} d={d} fill="none" markerEnd={markerEnd} />
      {moved > 0 && <path key={`pulse-${flashKey}`} className="mk-edge-pulse" style={style} d={d} fill="none" />}
      {showLabel && (
        <EdgeLabelRenderer>
          <div
            className={`mk-edge-label mk-edge-label--${kind} nodrag nopan ${selected ? 'mk-edge-label--selected' : ''} ${error ? 'mk-edge-label--error' : ''}`}
            style={{ transform: `translate(-50%, -50%) translate(${label.x}px, ${label.y}px)`, '--edge': kind === 'resource' ? data.colour : undefined }}
            data-testid={`edge-${id}-label`}
            title={title}
            onClick={() => { if (!readOnly) select('edge', id); }}
          >
            {short !== null && (
              <span className={`mk-edge-label__rate ${short.cut ? 'mk-edge-label__rate--cut' : ''}`}>{short.text}</span>
            )}
            {kind === 'resource' && <TypeTag type={data.type} colour={data.colour} />}
            {kind === 'resource' && afterStep && <Moved amount={moved} flashKey={flashKey} testid={`edge-${id}-moved`} />}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
});

/**
 * A trader leg, drawn as two segments: pool to trader, and trader to pool, in the colour of the
 * leg's type. One segment carries the label; clicking it selects the trader, whose inspector holds the legs.
 */
export const LegEdge = memo(function LegEdge({ source, target, data, markerEnd }) {
  const ends = useEnds(source, target);
  const routing = useViewStore((s) => s.routing);
  const moved = useRunStore((s) => s.display?.flows?.[data.flowKey]);
  const afterStep = useRunStore((s) => (s.display ? s.display.step >= 0 : false));
  const flashKey = useRunStore((s) => s.display?.step);
  const select = useDiagramStore((s) => s.select);
  const readOnly = useReplayStore(replayActive);
  if (!ends) return null;
  const { d, label } = geometry(ends, data, false, routing);
  const { leg, index, trader } = data;
  const short = shortExpression(leg.rate);
  const title = `${trader}, leg ${index + 1}: ${leg.from || '?'} → ${leg.to || '?'}\nrate ${leg.rate}${leg.type && leg.type !== '_' ? ` ${leg.type}` : ''}`
    + (afterStep ? `\nmoved ${exactNumber(moved || 0)}` : '');
  return (
    <>
      <path className="mk-edge-casing" d={d} fill="none" />
      <path className={`mk-edge mk-edge--leg ${moved > 0 ? 'mk-edge--moved' : ''}`} style={{ '--edge': data.colour }} d={d} fill="none" markerEnd={markerEnd}>
        <title>{title}</title>
      </path>
      {moved > 0 && <path key={`pulse-${flashKey}`} className="mk-edge-pulse" style={{ '--edge': data.colour }} d={d} fill="none" />}
      {data.labelled && (
        <EdgeLabelRenderer>
          <div className="mk-edge-label mk-edge-label--leg nodrag nopan" style={{ transform: `translate(-50%, -50%) translate(${label.x}px, ${label.y}px)`, '--edge': data.colour }}
               title={title} data-testid={`leg-${trader}-${index}-label`} onClick={() => { if (!readOnly) select('node', trader); }}>
            <span className="mk-edge-label__leg">{index + 1}</span>
            <span className={`mk-edge-label__rate ${short.cut ? 'mk-edge-label__rate--cut' : ''}`}>{short.text}</span>
            <TypeTag type={leg.type} colour={data.colour} />
            {afterStep && <Moved amount={moved} flashKey={flashKey} />}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
});

/**
 * A read: a faint dashed curve from a node to the register, end condition or assertion whose
 * expression names it. It moves nothing and is drawn beneath every connection; it shows where a
 * number comes from, not a part of the diagram, so it cannot be selected or edited.
 */
export const ReadsEdge = memo(function ReadsEdge({ source, target, data, markerEnd }) {
  const ends = useEnds(source, target);
  if (!ends) return null;
  const { d } = curved(ends[0], ends[1], data?.offset || 0);
  return (
    <path className="mk-edge mk-edge--reads" d={d} fill="none" markerEnd={markerEnd}>
      <title>{`${target} reads ${source}`}</title>
    </path>
  );
});

export const edgeTypes = { mk: MkEdge, leg: LegEdge, reads: ReadsEdge };
