import { useReactFlow } from '@xyflow/react';
import useDiagramStore from '../stores/diagramStore';
import { KIND_LABELS, NODE_KINDS } from '../lib/model';
import { ShapeIcon } from './shapes';

/** Click to add a node in the middle of the view, or drag it onto the canvas. */
export default function Palette() {
  const addNode = useDiagramStore((s) => s.addNode);
  const count = useDiagramStore((s) => s.nodes.length);
  const { screenToFlowPosition } = useReactFlow();

  const addAtCentre = (kind) => {
    const el = document.querySelector('[data-testid="canvas"]');
    const r = el?.getBoundingClientRect();
    const c = r ? screenToFlowPosition({ x: r.left + r.width / 2, y: r.top + r.height / 2 }) : { x: 0, y: 0 };
    const nudge = (count % 6) * 24;
    addNode(kind, { x: c.x - 44 + nudge, y: c.y - 28 + nudge });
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
      <p className="palette__hint">Click to add in the middle of the view, or drag onto the canvas. Select and press Delete to remove.</p>
    </aside>
  );
}
