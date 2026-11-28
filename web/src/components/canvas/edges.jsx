import { memo } from 'react';
import { EdgeLabelRenderer, useInternalNode } from '@xyflow/react';
import useRunStore from '../../stores/runStore';
import useDiagramStore from '../../stores/diagramStore';
import useReplayStore, { replayActive } from '../../stores/replayStore';
import { SHAPE_SIZE } from '../shapes';

const RADIUS = 31; // distance from a shape's centre at which an edge starts or ends

function centreOf(node) {
  const w = node.measured?.width ?? 88;
  const p = node.internals.positionAbsolute;
  return { x: p.x + w / 2, y: p.y + SHAPE_SIZE / 2 };
}

function toward(from, to, r) {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const len = Math.hypot(dx, dy) || 1;
  return { x: from.x + (dx / len) * r, y: from.y + (dy / len) * r };
}

/**
 * A quadratic curve between two shape centres, bowed sideways by `offset` so parallel connections
 * between the same two nodes stay apart. A connection from a node to itself is a loop above it.
 */
function geometry(a, b, offset, sameNode) {
  if (sameNode) {
    const h = 70 + Math.abs(offset);
    return {
      d: `M ${a.x - 13} ${a.y - 27} C ${a.x - 48} ${a.y - h}, ${a.x + 48} ${a.y - h}, ${a.x + 13} ${a.y - 27}`,
      label: { x: a.x, y: a.y - h * 0.78 },
    };
  }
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

function useEnds(source, target) {
  const s = useInternalNode(source);
  const t = useInternalNode(target);
  if (!s || !t || !s.internals?.positionAbsolute || !t.internals?.positionAbsolute) return null;
  return [centreOf(s), centreOf(t)];
}

export const MkEdge = memo(function MkEdge({ id, source, target, data, selected, markerEnd }) {
  const ends = useEnds(source, target);
  const moved = useRunStore((s) => s.display?.flows?.[id]);
  const afterStep = useRunStore((s) => (s.display ? s.display.step >= 0 : false));
  const flashKey = useRunStore((s) => s.display?.step);
  const error = useDiagramStore((s) => !!s.errorTargets[`edge:${id}`]);
  const select = useDiagramStore((s) => s.select);
  const readOnly = useReplayStore(replayActive);
  if (!ends) return null;
  const { d, label } = geometry(ends[0], ends[1], data?.offset || 0, source === target);
  const kind = data?.kind || 'resource';
  const cls = ['mk-edge', `mk-edge--${kind}`];
  if (selected) cls.push('mk-edge--selected');
  if (error) cls.push('mk-edge--error');
  if (moved > 0) cls.push('mk-edge--moved');

  let text = null;
  if (kind === 'resource') text = data.type && data.type !== '_' ? `${data.rate} ${data.type}` : data.rate;
  if (kind === 'activator') text = data.condition;

  return (
    <>
      <path className="react-flow__edge-interaction" d={d} fill="none" strokeOpacity={0} strokeWidth={18} />
      <path key={moved > 0 ? flashKey : 'still'} className={cls.join(' ')} d={d} fill="none" markerEnd={markerEnd} />
      {(text !== null || (kind === 'resource' && afterStep)) && (
        <EdgeLabelRenderer>
          <div
            className={`mk-edge-label mk-edge-label--${kind} nodrag nopan ${selected ? 'mk-edge-label--selected' : ''} ${error ? 'mk-edge-label--error' : ''}`}
            style={{ transform: `translate(-50%, -50%) translate(${label.x}px, ${label.y}px)` }}
            data-testid={`edge-${id}-label`}
            onClick={() => { if (!readOnly) select('edge', id); }}
          >
            {text !== null && <span className="mk-edge-label__rate">{text}</span>}
            {kind === 'resource' && afterStep && (
              <span key={flashKey} className={`mk-edge-label__moved ${moved > 0 ? 'mk-edge-label__moved--yes' : ''}`} data-testid={`edge-${id}-moved`}>
                {moved || 0}
              </span>
            )}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
});

/** A trader leg, drawn for orientation only: pool to trader, or trader to pool. Not interactive. */
export const LegEdge = memo(function LegEdge({ source, target, data, markerEnd }) {
  const ends = useEnds(source, target);
  const moved = useRunStore((s) => s.display?.flows?.[data.flowKey]);
  if (!ends) return null;
  const { d, label } = geometry(ends[0], ends[1], data.offset || 0, false);
  return (
    <>
      <path className={`mk-edge mk-edge--leg ${moved > 0 ? 'mk-edge--moved' : ''}`} d={d} fill="none" markerEnd={markerEnd} />
      {data.text && (
        <EdgeLabelRenderer>
          <div className="mk-edge-label mk-edge-label--leg" style={{ transform: `translate(-50%, -50%) translate(${label.x}px, ${label.y}px)` }}>
            <span className="mk-edge-label__rate">{data.text}</span>
            {moved > 0 && <span className="mk-edge-label__moved mk-edge-label__moved--yes">{moved}</span>}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
});

export const edgeTypes = { mk: MkEdge, leg: LegEdge };
