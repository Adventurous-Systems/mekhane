import { memo, useEffect, useMemo, useState } from 'react';
import { Handle, Position } from '@xyflow/react';
import { ShapeBody } from '../shapes';
import useRunStore from '../../stores/runStore';
import useDiagramStore from '../../stores/diagramStore';
import { isInteractive } from '../../lib/model';
import { colourOf, compactNumber, exactNumber, initialAmounts, typeColours, typeNamesKey } from '../../lib/display';

const HANDLE_TOP = 28;

/** Everything a node has in common: the shape, the activation marker, handles, state classes, label. */
function Frame({ id, kind, data, selected, value, exact, valueTestId, valueMuted = false, sub, children, connectable = true, tint }) {
  const interactive = kind === 'register' ? data.regMode === 'interactive' : data.activation === 'interactive';
  const fired = useRunStore((s) => !!s.display?.fired?.[id]);
  const flashKey = useRunStore((s) => s.display?.step);
  const pending = useRunStore((s) => s.pending.some((a) => (a.action === 'click' && a.node === id) || (a.action === 'set' && a.register === id)));
  const live = useRunStore((s) => !!s.state && !s.ended);
  const error = useDiagramStore((s) => !!s.errorTargets[`node:${id}`]);
  const clickable = live && isInteractive({ type: kind, data });
  const marker = data.activation === 'automatic' ? '*' : data.activation === 'start' ? 's' : null;

  const cls = ['mk-node', `mk-node--${kind}`];
  if (selected) cls.push('mk-node--selected');
  if (error) cls.push('mk-node--error');
  if (pending) cls.push('mk-node--pending');
  if (clickable) cls.push('mk-node--clickable');

  return (
    <div className={cls.join(' ')} data-testid={`node-${id}`} style={tint ? { '--tint': tint } : undefined}
         title={clickable ? 'Click to queue a click for the next step' : undefined}>
      <div className="mk-node__shape">
        <svg width="56" height="56" viewBox="0 0 56 56" aria-hidden="true">
          <ShapeBody kind={kind} interactive={interactive} random={kind === 'gate' && data.distribution === 'random'} />
        </svg>
        {value !== undefined && (
          <span className={`mk-node__value mk-node__value--len${Math.min(String(value).length, 7)}${valueMuted ? ' mk-node__value--muted' : ''}`} data-testid={valueTestId}
                title={exact !== undefined && String(exact) !== value ? exactNumber(exact) : undefined}>{value}</span>
        )}
        {marker && <span className="mk-node__marker" title={data.activation}>{marker}</span>}
        {fired && <span key={flashKey} className="mk-node__flash" />}
        {pending && <span className="mk-node__queued">queued</span>}
      </div>
      <div className="mk-node__label">{id}</div>
      {children}
      {sub && <div className="mk-node__sub" title={sub}>{sub}</div>}
      <Handle type="target" position={Position.Left} isConnectable={connectable} style={{ top: HANDLE_TOP, left: 14 }} />
      <Handle type="source" position={Position.Right} isConnectable={connectable} style={{ top: HANDLE_TOP, right: 14 }} />
    </div>
  );
}

/**
 * A pool shows its amount inside the shape when it holds one type. A pool of several types shows
 * each type's amount on its own line beneath the shape, never their sum, which mixes units.
 */
const PoolNode = memo(function PoolNode({ id, data, selected }) {
  const amounts = useRunStore((s) => s.display?.amounts?.[id]);
  const hasRun = useRunStore((s) => !!s.display);
  const typeKey = useDiagramStore(typeNamesKey);
  const colours = useMemo(() => typeColours(typeKey), [typeKey]);
  const start = initialAmounts(data);
  const current = hasRun ? (amounts || {}) : start;
  // The types the pool starts with or holds now, sorted; a type that ran out still shows 0.
  const types = [...new Set([...Object.keys(start), ...Object.keys(current)])].sort();
  const sub = data.max != null ? `max ${data.max}` : null;
  if (types.length <= 1) {
    const type = types[0] || '_';
    const total = current[type] || 0;
    return (
      <Frame id={id} kind="pool" data={data} selected={selected} value={compactNumber(total)} exact={total} valueTestId={`node-${id}-amount`} sub={sub}
             tint={type !== '_' ? colourOf(colours, type) : undefined}>
        {type !== '_' && <div className="mk-node__type mono" style={{ color: colourOf(colours, type) }}>{type}</div>}
      </Frame>
    );
  }
  const title = types.map((t) => `${exactNumber(current[t] || 0)} ${t}`).join('\n');
  return (
    <Frame id={id} kind="pool" data={data} selected={selected} value={`${types.length} types`} valueMuted valueTestId={`node-${id}-types`} sub={sub}>
      <ul className="mk-node__amounts" data-testid={`node-${id}-amounts`} title={title}>
        {types.map((t) => (
          <li key={t} className="mk-node__amount" data-testid={`node-${id}-amount-${t}`}>
            <span className="mk-node__amount-key" style={{ background: colourOf(colours, t) }} aria-hidden="true" />
            <span className="mk-node__amount-value">{compactNumber(current[t] || 0)}</span>
            <span className="mk-node__amount-type" style={{ color: colourOf(colours, t) }}>{t === '_' ? 'untyped' : t}</span>
          </li>
        ))}
      </ul>
    </Frame>
  );
});

const SourceNode = memo(function SourceNode({ id, data, selected }) {
  return <Frame id={id} kind="source" data={data} selected={selected} />;
});

const DrainNode = memo(function DrainNode({ id, data, selected }) {
  return <Frame id={id} kind="drain" data={data} selected={selected} />;
});

const ConverterNode = memo(function ConverterNode({ id, data, selected }) {
  return <Frame id={id} kind="converter" data={data} selected={selected} />;
});

const GateNode = memo(function GateNode({ id, data, selected }) {
  return <Frame id={id} kind="gate" data={data} selected={selected} sub={data.distribution === 'random' ? 'random' : null} />;
});

const DelayNode = memo(function DelayNode({ id, data, selected }) {
  const queue = useRunStore((s) => (s.display?.latest ? s.state?.delays?.[id] : null));
  const inTransit = Array.isArray(queue) ? queue.reduce((a, q) => a + (Array.isArray(q) ? q[1] || 0 : 0), 0) : 0;
  const sub = `delay ${data.delay}${inTransit ? ` · ${inTransit} in transit` : ''}`;
  return <Frame id={id} kind="delay" data={data} selected={selected} sub={sub} />;
});

const TraderNode = memo(function TraderNode({ id, data, selected }) {
  return <Frame id={id} kind="trader" data={data} selected={selected} connectable={false} />;
});

/** An interactive register shows a number box while the run is live; typing queues a `set`. */
function RegisterBox({ id, current }) {
  const queued = useRunStore((s) => s.pending.find((a) => a.action === 'set' && a.register === id));
  const setRegister = useRunStore((s) => s.setRegister);
  const [text, setText] = useState(String(queued ? queued.value : current ?? 0));
  useEffect(() => { if (!queued) setText(String(current ?? 0)); }, [current, queued]);
  return (
    <input
      className="mk-node__input nodrag nopan"
      type="number"
      step="1"
      value={text}
      data-testid={`node-${id}-set`}
      aria-label={`Set ${id} for the next step`}
      onChange={(e) => {
        setText(e.target.value);
        if (/^-?\d+$/.test(e.target.value.trim())) setRegister(id, parseInt(e.target.value, 10));
      }}
    />
  );
}

const RegisterNode = memo(function RegisterNode({ id, data, selected }) {
  const value = useRunStore((s) => s.display?.registers?.[id]);
  const latest = useRunStore((s) => !!s.display?.latest && !!s.state && !s.ended);
  const interactive = data.regMode === 'interactive';
  const raw = value !== undefined ? value : interactive ? data.initial : undefined;
  const shown = raw !== undefined ? compactNumber(raw) : '–';
  return (
    <Frame id={id} kind="register" data={data} selected={selected} value={shown} exact={raw} valueTestId={`node-${id}-value`}
           sub={interactive ? (latest ? null : 'interactive') : `= ${data.expression}`}>
      {interactive && latest && <RegisterBox id={id} current={value} />}
    </Frame>
  );
});

const EndNode = memo(function EndNode({ id, data, selected }) {
  return <Frame id={id} kind="end" data={data} selected={selected} sub={data.condition} />;
});

const AssertionNode = memo(function AssertionNode({ id, data, selected }) {
  return <Frame id={id} kind="assertion" data={data} selected={selected} sub={data.condition} />;
});

export const nodeTypes = {
  pool: PoolNode,
  source: SourceNode,
  drain: DrainNode,
  converter: ConverterNode,
  gate: GateNode,
  delay: DelayNode,
  trader: TraderNode,
  register: RegisterNode,
  end: EndNode,
  assertion: AssertionNode,
};
