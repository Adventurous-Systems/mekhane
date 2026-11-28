import { useReactFlow } from '@xyflow/react';
import useDiagramStore from '../stores/diagramStore';
import { KIND_LABELS, NODE_KINDS } from '../lib/model';
import { ShapeIcon } from './shapes';

/** The grid position nearest `at`, spiralling outwards, where a new node would not cover another. */
function freeSpot(at, nodes) {
  const clear = (p) => nodes.every((n) => Math.abs(n.position.x - p.x) > 110 || Math.abs(n.position.y - p.y) > 100);
  for (let ring = 0; ring < 8; ring += 1) {
    for (let dy = -ring; dy <= ring; dy += 1) {
      for (let dx = -ring; dx <= ring; dx += 1) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) !== ring) continue;
        const p = { x: at.x + dx * 130, y: at.y + dy * 115 };
        if (clear(p)) return p;
      }
    }
  }
  return at;
}

/** Click to add a node in the middle of the view, or drag it onto the canvas. */
export default function Palette() {
  const addNode = useDiagramStore((s) => s.addNode);
  const { screenToFlowPosition } = useReactFlow();

  const addAtCentre = (kind) => {
    const el = document.querySelector('[data-testid="canvas"]');
    const r = el?.getBoundingClientRect();
    const c = r ? screenToFlowPosition({ x: r.left + r.width / 2, y: r.top + r.height / 2 }) : { x: 0, y: 0 };
    addNode(kind, freeSpot({ x: c.x - 44, y: c.y - 28 }, useDiagramStore.getState().nodes));
  };

  return (
    <aside className="palette" aria-label="Node palette">
      <h2 className="panel-title">Nodes</h2>
      <ul className="palette__list">
        {NODE_KINDS.map((kind) => (
          <li key={kind}>
            <button
              type="button"
              className="palette__item"
              draggable
              onDragStart={(e) => {
                e.dataTransfer.setData('application/x-mekhane-kind', kind);
                e.dataTransfer.effectAllowed = 'copy';
              }}
              onClick={() => addAtCentre(kind)}
              data-testid={`palette-${kind}`}
              title={`Add a ${KIND_LABELS[kind].toLowerCase()} (click, or drag onto the canvas)`}
            >
              <ShapeIcon kind={kind} />
              <span>{KIND_LABELS[kind]}</span>
            </button>
          </li>
        ))}
      </ul>
      <p className="palette__hint">Click or drag to add. Delete removes the selection.</p>
    </aside>
  );
}
