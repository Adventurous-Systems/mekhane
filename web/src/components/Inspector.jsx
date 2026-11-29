import useDiagramStore from '../stores/diagramStore';
import useRunStore from '../stores/runStore';
import {
  ACTIVATIONS, DISTRIBUTIONS, HAS_ACTIVATION, HAS_HOW, HAS_MODE, HOWS, KIND_LABELS, MODES, RESOLUTIONS,
  isInteractive, itemTypeOf, poolTotal,
} from '../lib/model';
import { IdField, IdInput, IntField, IntInput, SelectField, TextField } from './fields';
import { HeldItems, InitialItems, ItemSelection, ItemTypes } from './ItemPanels';
import useSweepStore from '../stores/sweepStore';
import useServiceStore from '../stores/serviceStore';
import { parseValues, sweepSize } from '../lib/sweep';
import { ShapeIcon } from './shapes';

const EXPR_HINT = 'Integer expression: pool ids give amounts, $name a parameter.';

function PoolInitial({ node, update }) {
  const rows = node.data.initial;
  const types = useDiagramStore((s) => s.types);
  const set = (i, patch) => update({ initial: rows.map((r, j) => (j === i ? { ...r, ...patch } : r)) });
  // An item type starts with a count of items alike, or with a list that names each one.
  const listed = (r) => Array.isArray(r.items);
  const toggle = (i, r) => set(i, listed(r) ? { items: undefined, amount: r.items.length } : { items: [] });
  return (
    <div className="field">
      <span className="field__label">Initial amounts</span>
      <table className="kv">
        <thead><tr><th>Type</th><th>Amount</th><th aria-label="Remove" /></tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i}>
              <td><input className="field__input field__input--mono" value={r.type} spellCheck={false} onChange={(e) => set(i, { type: e.target.value })} data-testid={`pool-initial-${i}-type`} /></td>
              <td>
                {listed(r)
                  ? <span className="field__note" data-testid={`pool-initial-${i}-listed`}>{r.items.length} listed below</span>
                  : <IntInput value={r.amount} min={0} onChange={(v) => set(i, { amount: v })} testid={`pool-initial-${i}-amount`} />}
                {itemTypeOf(types, r.type) && (
                  <button type="button" className="btn btn--small" onClick={() => toggle(i, r)} data-testid={`pool-initial-${i}-toggle`}
                          title={listed(r) ? 'Start with a number of items alike' : 'Name each item and give its attributes'}>
                    {listed(r) ? 'Use a count' : 'List the items'}
                  </button>
                )}
              </td>
              <td><button type="button" className="btn btn--icon" title="Remove this type" onClick={() => update({ initial: rows.filter((_, j) => j !== i) })}>&times;</button></td>
            </tr>
          ))}
        </tbody>
      </table>
      <button type="button" className="btn btn--small" onClick={() => update({ initial: [...rows, { type: rows.length ? '' : '_', amount: 0 }] })}>Add a type</button>
      <span className="field__hint">The default type is _. Amounts are whole numbers, 0 or more.</span>
      {rows.map((r, i) => {
        const itemType = itemTypeOf(types, r.type);
        return listed(r) && itemType
          ? <InitialItems key={i} poolId={node.id} row={r} itemType={itemType} onChange={(items) => set(i, { items, amount: items.length })} />
          : null;
      })}
    </div>
  );
}

function CurrentAmounts({ id }) {
  const amounts = useRunStore((s) => s.display?.amounts?.[id]);
  const step = useRunStore((s) => s.display?.step);
  if (step === undefined) return null;
  const entries = Object.entries(amounts || {});
  return (
    <div className="field">
      <span className="field__label">{step < 0 ? 'Amounts at the start' : `Amounts after step ${step}`}</span>
      <table className="kv kv--readonly" data-testid={`inspector-${id}-amounts`}>
        <tbody>
          {entries.length ? entries.map(([t, v]) => <tr key={t}><td className="mono">{t}</td><td className="num">{v}</td></tr>)
            : <tr><td colSpan={2} className="muted">empty</td></tr>}
          <tr className="kv__total"><td>total</td><td className="num">{poolTotal(amounts)}</td></tr>
        </tbody>
      </table>
    </div>
  );
}

function TraderLegs({ node, update, pools }) {
  const legs = node.data.legs;
  const types = useDiagramStore((s) => s.types);
  const set = (i, patch) => update({ legs: legs.map((l, j) => (j === i ? { ...l, ...patch } : l)) });
  const options = [['', '(choose a pool)'], ...pools.map((p) => [p, p])];
  return legs.map((leg, i) => (
    <fieldset key={i} className="leg">
      <legend>Leg {i + 1}</legend>
      <div className="row2">
        <SelectField label="From pool" value={leg.from} options={options} onChange={(v) => set(i, { from: v })} />
        <SelectField label="To pool" value={leg.to} options={options} onChange={(v) => set(i, { to: v })} />
      </div>
      <div className="row2">
        <TextField label="Type" value={leg.type} onChange={(v) => set(i, { type: v })} />
        <TextField label="Rate" value={leg.rate} onChange={(v) => set(i, { rate: v })} />
      </div>
      {itemTypeOf(types, leg.type) && (
        <ItemSelection data={leg} update={(patch) => set(i, patch)} itemType={itemTypeOf(types, leg.type)} fromPool testid={`leg-${i}-selection`} />
      )}
    </fieldset>
  ));
}

function NodeInspector({ node }) {
  const updateNodeData = useDiagramStore((s) => s.updateNodeData);
  const renameNode = useDiagramStore((s) => s.renameNode);
  const deleteNode = useDiagramStore((s) => s.deleteNode);
  const pools = useDiagramStore((s) => s.nodes.filter((n) => n.type === 'pool').map((n) => n.id).sort().join(' '));
  const live = useRunStore((s) => !!s.state && !s.ended);
  const ended = useRunStore((s) => s.ended);
  const queued = useRunStore((s) => s.pending.some((a) => a.action === 'click' && a.node === node.id));
  const toggleClick = useRunStore((s) => s.toggleClick);
  const { id, type: kind, data } = node;
  const update = (patch) => updateNodeData(id, patch);

  return (
    <div className="inspector__body" key={id}>
      <div className="inspector__head">
        <ShapeIcon kind={kind} size={26} />
        <h2 className="panel-title">{KIND_LABELS[kind]}</h2>
      </div>
      <IdField label="Id" value={id} onCommit={(v) => renameNode(id, v)} testid="inspector-id"
               hint="Renaming updates connections and trader legs, not expressions." />
      {/* What the run shows for this node comes first, so it is in view without scrolling. */}
      {kind === 'pool' && <CurrentAmounts id={id} />}
      {(kind === 'pool' || kind === 'delay') && <HeldItems id={id} kind={kind} />}

      {HAS_ACTIVATION.has(kind) && (
        <SelectField label="Activation" value={data.activation} options={ACTIVATIONS} onChange={(v) => update({ activation: v })} testid="inspector-activation" />
      )}
      {HAS_MODE.has(kind) && <SelectField label="Mode" value={data.mode} options={MODES} onChange={(v) => update({ mode: v })} />}
      {kind === 'source' && <p className="field__note">A source always pushes.</p>}
      {kind === 'drain' && <p className="field__note">A drain always pulls.</p>}
      {HAS_HOW.has(kind) && <SelectField label="How" value={data.how} options={HOWS} onChange={(v) => update({ how: v })}
                                          hint="any: each connection moves what it can. all: all move in full or none." />}

      {kind === 'pool' && (
        <>
          <PoolInitial node={node} update={update} />
          <IntField label="Capacity (max)" value={data.max} min={0} allowEmpty placeholder="no limit" onChange={(v) => update({ max: v })} testid="inspector-max" />
        </>
      )}
      {kind === 'gate' && (
        <SelectField label="Distribution" value={data.distribution} options={DISTRIBUTIONS} onChange={(v) => update({ distribution: v })}
                     hint="deterministic: outgoing rates are weights. random: percentages." />
      )}
      {kind === 'delay' && (
        <>
          <TextField label="Delay (steps)" value={data.delay} onChange={(v) => update({ delay: v })} hint={EXPR_HINT} />
          <p className="field__note">A delay is active only when a unit is due. It takes exactly one outgoing resource connection, with rate all.</p>
        </>
      )}
      {kind === 'trader' && <TraderLegs node={node} update={update} pools={pools ? pools.split(' ') : []} />}
      {kind === 'register' && (
        <>
          <div className="field">
            <span className="field__label">Register</span>
            <div className="seg">
              <button type="button" className={`seg__btn ${data.regMode === 'computed' ? 'seg__btn--on' : ''}`} onClick={() => update({ regMode: 'computed' })}>Computed</button>
              <button type="button" className={`seg__btn ${data.regMode === 'interactive' ? 'seg__btn--on' : ''}`} onClick={() => update({ regMode: 'interactive' })}>Interactive</button>
            </div>
          </div>
          {data.regMode === 'computed'
            ? <TextField label="Expression" value={data.expression} onChange={(v) => update({ expression: v })} hint={EXPR_HINT} />
            : <IntField label="Initial value" value={data.initial} onChange={(v) => update({ initial: v ?? 0 })} hint="Changed during a run only by a set input." />}
        </>
      )}
      {(kind === 'end' || kind === 'assertion') && (
        <TextField label="Condition" value={data.condition} onChange={(v) => update({ condition: v })} testid="inspector-condition"
                   hint={kind === 'end' ? 'The run stops after a step in which this holds.' : 'A violation is recorded after each step in which this does not hold.'} />
      )}
      {kind === 'assertion' && <TextField label="Message" value={data.message} mono={false} onChange={(v) => update({ message: v })} />}

      {isInteractive(node) && (
        <div className="field">
          <span className="field__label">Next step</span>
          <button type="button" className={`btn ${queued ? 'btn--on' : ''}`} disabled={!live} onClick={() => toggleClick(id)}>
            {queued ? 'Click queued (cancel)' : 'Queue a click'}
          </button>
          <span className="field__hint">
            {live ? 'Or click the node on the canvas.' : ended ? 'The run has ended. Reset to start again.' : 'Start a run (Reset or Step) to click interactive nodes.'}
          </span>
        </div>
      )}

      <div className="inspector__foot">
        <button type="button" className="btn btn--danger" onClick={() => deleteNode(id)}>Delete node</button>
      </div>
    </div>
  );
}

function EdgeInspector({ edge }) {
  const updateEdgeData = useDiagramStore((s) => s.updateEdgeData);
  const renameEdge = useDiagramStore((s) => s.renameEdge);
  const deleteEdge = useDiagramStore((s) => s.deleteEdge);
  const moved = useRunStore((s) => (s.display ? s.display.flows[edge.id] || 0 : null));
  const step = useRunStore((s) => s.display?.step);
  const types = useDiagramStore((s) => s.types);
  const fromPool = useDiagramStore((s) => s.nodes.find((n) => n.id === edge.source)?.type === 'pool');
  const { id, data } = edge;
  const itemType = data.kind === 'resource' ? itemTypeOf(types, data.type || '_') : undefined;
  const update = (patch) => updateEdgeData(id, patch);
  const title = { resource: 'Resource connection', trigger: 'Trigger', activator: 'Activator' }[data.kind];
  return (
    <div className="inspector__body" key={id}>
      <div className="inspector__head"><h2 className="panel-title">{title}</h2></div>
      <IdField label="Id" value={id} onCommit={(v) => renameEdge(id, v)} testid="inspector-id" />
      <p className="field__note mono">{edge.source} &rarr; {edge.target}</p>
      {data.kind === 'resource' && (
        <>
          <TextField label="Rate" value={data.rate} onChange={(v) => update({ rate: v })} testid="inspector-rate"
                     hint="Integer expression, or all, dice(n), range(a, b), every(n, x)." />
          <TextField label="Resource type" value={data.type} onChange={(v) => update({ type: v })} testid="inspector-type"
                     hint={itemType ? 'An item type: each unit is followed.' : '_ is the default type.'} />
          {moved !== null && step >= 0 && <p className="field__note">Moved {moved} in step {step}.</p>}
          {itemType && <ItemSelection data={data} update={update} itemType={itemType} fromPool={fromPool} />}
        </>
      )}
      {data.kind === 'activator' && (
        <TextField label="Condition" value={data.condition} onChange={(v) => update({ condition: v })}
                   hint="The target may fire only while this holds, read at the start of the step." />
      )}
      {data.kind === 'trigger' && <p className="field__note">When the origin fires and is satisfied, the target fires in the next step.</p>}
      <div className="inspector__foot">
        <button type="button" className="btn btn--danger" onClick={() => deleteEdge(id)}>Delete connection</button>
      </div>
    </div>
  );
}

/** Run sweep: every parameter switched to a sweep becomes an axis of the grid. */
function SweepRunner({ params }) {
  const runs = useRunStore((s) => s.runs);
  const steps = useRunStore((s) => s.runSteps);
  const status = useSweepStore((s) => s.status);
  const down = useServiceStore((s) => s.status === 'down');
  const swept = params.filter((p) => p.sweep?.on);
  if (!swept.length) {
    return params.length ? <p className="field__hint">Tick Sweep beside a parameter to run it over a list of values.</p> : null;
  }
  const grid = {};
  let problem = null;
  for (const p of swept) {
    const r = parseValues(p.sweep.text);
    if (r.problem) { problem = `${p.name}: ${r.problem}`; break; }
    grid[p.name] = r.values;
  }
  const size = problem ? null : sweepSize(grid, runs, steps);
  return (
    <div className="field" data-testid="sweep-runner">
      <button type="button" className="btn btn--primary" disabled={!!problem || !!size?.problem || status === 'busy' || down}
              onClick={() => useSweepStore.getState().run(grid)} data-testid="run-sweep">
        {status === 'busy' ? 'Running the sweep…' : 'Run sweep'}
      </button>
      <span className={`field__hint ${problem || size?.problem ? 'field__hint--warn' : ''}`} data-testid="sweep-size">
        {problem || size.problem || `${size.total} run${size.total === 1 ? '' : 's'} of ${steps} steps: ${size.points} value${size.points === 1 ? '' : 's'}${swept.length > 1 ? ' combined' : ''} × ${runs} run${runs === 1 ? '' : 's'} each (set in the run bar).`}
      </span>
    </div>
  );
}

function DiagramSettings() {
  const diagramId = useDiagramStore((s) => s.diagramId);
  const resolution = useDiagramStore((s) => s.resolution);
  const params = useDiagramStore((s) => s.params);
  const setDiagramId = useDiagramStore((s) => s.setDiagramId);
  const setResolution = useDiagramStore((s) => s.setResolution);
  const addParam = useDiagramStore((s) => s.addParam);
  const renameParam = useDiagramStore((s) => s.renameParam);
  const setParamValue = useDiagramStore((s) => s.setParamValue);
  const removeParam = useDiagramStore((s) => s.removeParam);
  const setParamSweep = useDiagramStore((s) => s.setParamSweep);
  return (
    <div className="inspector__body">
      <div className="inspector__head"><h2 className="panel-title">Diagram</h2></div>
      <IdField label="Diagram id" value={diagramId} onCommit={setDiagramId} testid="diagram-id" />
      <SelectField
        label="Resolution"
        value={resolution}
        options={[['mm', 'mm: groups, shuffled with the seed'], ['sorted', 'sorted: groups, by id'], ['shuffled', 'shuffled: one group, shuffled']]
          .filter(([v]) => RESOLUTIONS.includes(v))}
        onChange={setResolution}
        testid="diagram-resolution"
      />
      <div className="field">
        <span className="field__label">Parameters</span>
        {params.length ? (
          <table className="kv kv--params">
            <thead><tr><th>Name</th><th>Value</th><th title="Sweep this parameter over a list of values">Sweep</th><th aria-label="Remove" /></tr></thead>
            <tbody>
              {params.map((p, i) => {
                const sweeping = !!p.sweep?.on;
                const parsed = sweeping ? parseValues(p.sweep.text) : null;
                return (
                  <tr key={i}>
                    <td><IdInput value={p.name} onCommit={(v) => renameParam(i, v)} testid={`param-${p.name}-name`} /></td>
                    <td>
                      {sweeping ? (
                        <input className={`field__input field__input--mono ${parsed.problem && p.sweep.text ? 'field__input--bad' : ''}`} value={p.sweep.text}
                               placeholder="1, 2, 3 or 1..5" spellCheck={false} data-testid={`param-${p.name}-values`}
                               title={parsed.problem || `${parsed.values.length} value${parsed.values.length === 1 ? '' : 's'}`}
                               onChange={(e) => setParamSweep(i, { text: e.target.value })} />
                      ) : <IntInput value={p.value} onChange={(v) => setParamValue(i, v)} testid={`param-${p.name}-value`} />}
                    </td>
                    <td className="kv__check">
                      <input type="checkbox" checked={sweeping} aria-label={`Sweep ${p.name}`} data-testid={`param-${p.name}-sweep`}
                             onChange={(e) => setParamSweep(i, e.target.checked ? { on: true, text: p.sweep?.text || String(p.value) } : { on: false })} />
                    </td>
                    <td><button type="button" className="btn btn--icon" title="Remove this parameter" onClick={() => removeParam(i)}>&times;</button></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : <span className="field__hint">None. Expressions read a parameter as $name.</span>}
        <button type="button" className="btn btn--small" onClick={addParam} data-testid="add-param">Add a parameter</button>
      </div>
      <SweepRunner params={params} />
      <ItemTypes />
      <p className="field__note">Select a node or connection to edit it.</p>
    </div>
  );
}

export default function Inspector() {
  const node = useDiagramStore((s) => (s.selection?.kind === 'node' ? s.nodes.find((n) => n.id === s.selection.id) : null));
  const edge = useDiagramStore((s) => (s.selection?.kind === 'edge' ? s.edges.find((e) => e.id === s.selection.id) : null));
  return (
    <aside className="inspector" aria-label="Inspector" data-testid="inspector">
      {node ? <NodeInspector key={`n:${node.id}`} node={node} /> : edge ? <EdgeInspector key={`e:${edge.id}`} edge={edge} /> : <DiagramSettings />}
    </aside>
  );
}

