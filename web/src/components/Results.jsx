import { useEffect, useMemo, useRef, useState } from 'react';
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import useRunStore from '../stores/runStore';
import useDiagramStore from '../stores/diagramStore';
import useReplayStore, { replayActive } from '../stores/replayStore';
import useSweepStore from '../stores/sweepStore';
import { describeEvent } from '../lib/activity';
import { poolTotal } from '../lib/model';
import SweepView from './SweepView';

// Categorical slots in fixed order (validated reference palette, light mode). A ninth series is not
// given a generated hue: it is drawn in neutral grey and hidden until the reader turns it on.
const SERIES = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647'];
const OVERFLOW = '#8a939d';

function useSeries() {
  const nodes = useDiagramStore((s) => s.nodes);
  const key = nodes.filter((n) => n.type === 'pool' || n.type === 'register').map((n) => `${n.type}:${n.id}`).sort().join(' ');
  return useMemo(() => {
    if (!key) return [];
    const items = key.split(' ').map((k) => { const [kind, id] = k.split(':'); return { kind, id }; });
    items.sort((a, b) => (a.kind === b.kind ? (a.id < b.id ? -1 : 1) : a.kind === 'pool' ? -1 : 1));
    return items.map((it, i) => ({ ...it, colour: SERIES[i] || OVERFLOW, overflow: i >= SERIES.length }));
  }, [key]);
}

const CMP = '~cmp';

function Chart({ series, rows, hidden, toggle, compareTitle }) {
  const display = useRunStore((s) => s.display);
  const history = useRunStore((s) => s.history);
  const setView = useRunStore((s) => s.setView);
  const visible = series.filter((s) => !hidden.has(s.id));
  const dots = rows.length <= 40;
  const valueAt = (id) => {
    const row = display ? rows.find((r) => r.step === display.step) : null;
    return row ? row[id] : undefined;
  };
  return (
    <div className="chart" data-testid="chart-area">
      <div className="chart__legend" role="list">
        {series.map((s) => (
          <button key={s.id} type="button" role="listitem" className={`legend-item ${hidden.has(s.id) ? 'legend-item--off' : ''}`}
                  onClick={() => toggle(s.id)} title={hidden.has(s.id) ? 'Show this series' : 'Hide this series'}>
            <span className="legend-item__key" style={{ background: s.colour }} />
            <span className="mono">{s.id}</span>
            {s.kind === 'register' && <span className="muted">reg</span>}
            {valueAt(s.id) !== undefined && <span className="legend-item__value">{valueAt(s.id)}</span>}
          </button>
        ))}
        {compareTitle && (
          <span className="legend-item legend-item--note" data-testid="chart-compare-key">
            <svg width="18" height="4" aria-hidden="true"><line x1="0" y1="2" x2="18" y2="2" stroke="#5b6776" strokeWidth="2" strokeDasharray="4 3" /></svg>
            dashed: {compareTitle}
          </span>
        )}
      </div>
      <div className="chart__plot" data-testid="chart" data-points={rows.length} data-compare={compareTitle ? 'true' : 'false'}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart
            data={rows}
            margin={{ top: 8, right: 18, bottom: 0, left: 0 }}
            onClick={(st) => {
              // Rows match the history one to one, so the tooltip index is the history index.
              const index = Number(st?.activeTooltipIndex ?? st?.activeIndex);
              if (Number.isInteger(index) && index >= 0 && index < history.length) { setView(index); return; }
              const label = Number(st?.activeLabel);
              const i = Number.isFinite(label) ? history.findIndex((h) => h.step === label) : -1;
              if (i >= 0) setView(i);
            }}
          >
            <CartesianGrid stroke="#e7e7e7" vertical={false} />
            <XAxis dataKey="step" type="number" domain={['dataMin', 'dataMax']} allowDecimals={false}
                   tick={{ fill: '#666666', fontSize: 11 }} stroke="#c2c2c2" tickLine={false} />
            <YAxis allowDecimals={false} width={48} tick={{ fill: '#666666', fontSize: 11 }} stroke="#c2c2c2" tickLine={false} />
            <Tooltip
              isAnimationActive={false}
              labelFormatter={(v) => (Number(v) < 0 ? 'Start' : `After step ${v}`)}
              contentStyle={{ borderRadius: 6, border: '1px solid #d9dee5', fontSize: 12, color: '#191919' }}
            />
            {display && <ReferenceLine x={display.step} stroke="#9aa3ad" strokeDasharray="3 3" />}
            {visible.map((s) => (
              <Line key={s.id} type="linear" dataKey={s.id} name={s.id} stroke={s.colour} strokeWidth={2}
                    dot={dots ? { r: 4, strokeWidth: 2, stroke: '#ffffff', fill: s.colour } : false}
                    activeDot={{ r: 5, strokeWidth: 2, stroke: '#ffffff' }} isAnimationActive={false} connectNulls />
            ))}
            {compareTitle && visible.map((s) => (
              <Line key={`${s.id}${CMP}`} type="linear" dataKey={`${s.id}${CMP}`} name={`${s.id} (compared)`} stroke={s.colour} strokeWidth={2}
                    strokeDasharray="6 4" strokeOpacity={0.85} dot={false} activeDot={{ r: 4, strokeWidth: 2, stroke: '#ffffff' }}
                    isAnimationActive={false} connectNulls />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

function Table({ series, rows }) {
  const display = useRunStore((s) => s.display);
  const history = useRunStore((s) => s.history);
  const setView = useRunStore((s) => s.setView);
  return (
    <div className="table-wrap">
      <table className="data-table">
        <thead><tr><th>Step</th>{series.map((s) => <th key={s.id} className="mono">{s.id}</th>)}</tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.step} className={display?.step === r.step ? 'data-table__row--on' : ''} onClick={() => {
              const i = history.findIndex((h) => h.step === r.step);
              if (i >= 0) setView(i);
            }}>
              <td className="num">{r.step < 0 ? 'start' : r.step}</td>
              {series.map((s) => <td key={s.id} className="num">{r[s.id] ?? ''}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Scrubber() {
  const history = useRunStore((s) => s.history);
  const display = useRunStore((s) => s.display);
  const setView = useRunStore((s) => s.setView);
  if (!display) return null;
  const first = history[0].step;
  const last = history[history.length - 1].step;
  return (
    <div className="scrubber">
      <input type="range" min={0} max={history.length - 1} step={1} value={display.index} disabled={history.length < 2}
             onChange={(e) => setView(Number(e.target.value))} data-testid="scrubber" aria-label="Step shown on the canvas" />
      <span className="scrubber__text mono" data-testid="scrubber-step">
        {display.step < 0 ? 'start' : `step ${display.step}`} <span className="muted">({first < 0 ? 'start' : first}&ndash;{last})</span>
      </span>
    </div>
  );
}

function EventList() {
  const display = useRunStore((s) => s.display);
  if (!display) return <p className="muted pad">No run yet.</p>;
  const events = display.events.filter((e) => e.kind !== 'state');
  return (
    <div className="list" data-testid="events">
      <p className="list__head">{display.step < 0 ? 'Before step 0' : `Step ${display.step}`}: {events.length} event{events.length === 1 ? '' : 's'}</p>
      {events.length === 0 && <p className="muted pad">Nothing moved.</p>}
      {events.map((e, i) => (
        // Events of one step have no id; their order is the trace order.
        <div key={i} className="list__row" data-testid="event" data-kind={e.kind}>
          <span className={`tag tag--${e.kind}`}>{e.kind}</span>
          <span className="mono">{describeEvent(e)}</span>
        </div>
      ))}
    </div>
  );
}

function Violations({ violations }) {
  const history = useRunStore((s) => s.history);
  const setView = useRunStore((s) => s.setView);
  if (!violations.length) return <p className="muted pad">No violations in this run.</p>;
  return (
    <div className="list" data-testid="violations">
      {violations.map((v, i) => (
        <button key={i} type="button" className="list__row list__row--btn" onClick={() => {
          const at = history.findIndex((h) => h.step === v.step);
          if (at >= 0) setView(at);
        }}>
          <span className="tag tag--violation">{v.step < 0 ? 'start' : `step ${v.step}`}</span>
          <span><span className="mono">{v.source}</span>: {v.message}</span>
        </button>
      ))}
    </div>
  );
}

/** Run errors first, then validation errors, without repeating one the two share. */
function uniqueErrors(runErrors, validationErrors) {
  const seen = new Set();
  return [...runErrors.map((e) => ({ ...e, from: 'run' })), ...validationErrors.map((e) => ({ ...e, from: 'check' }))]
    .filter((e) => { const k = `${e.loc}|${e.msg}`; if (seen.has(k)) return false; seen.add(k); return true; });
}

function Errors({ errors }) {
  const validation = useDiagramStore((s) => s.validation);
  const runErrors = useDiagramStore((s) => s.runErrors);
  const select = useDiagramStore((s) => s.select);
  const runError = useRunStore((s) => s.error);
  const status = {
    idle: 'Not checked yet.',
    pending: 'Checking…',
    ok: 'The service finds no errors in the diagram.',
    invalid: 'The service reports errors in the diagram.',
    unavailable: 'Not checked: the service is not reachable.',
  }[validation.status];
  return (
    <div className="list" data-testid="errors">
      <p className="list__head">{status}</p>
      {runError && !runErrors.length && <div className="list__row"><span className="tag tag--error">run</span><span>{runError.message}</span></div>}
      {errors.map((e, i) => (
        <button key={i} type="button" className="list__row list__row--btn" disabled={!e.target || e.target.kind === 'param'}
                onClick={() => e.target && select(e.target.kind, e.target.id)} title={e.target ? `Select ${e.target.id}` : undefined}>
          <span className="tag tag--error">{e.from}</span>
          <span>
            {e.loc && <span className="mono loc">{e.loc}</span>} {e.msg}
            {e.target && <span className="muted"> ({e.target.kind === 'edge' ? 'connection' : e.target.kind} {e.target.id})</span>}
          </span>
        </button>
      ))}
    </div>
  );
}

const timeOf = new Intl.DateTimeFormat('en-GB', { hour: '2-digit', minute: '2-digit', second: '2-digit' });

/** What a session entry did, in a few words. */
function describeAction(e) {
  switch (e.action) {
    case 'click': return `clicked ${e.node}`;
    case 'set': return `set ${e.register} = ${e.value}`;
    case 'param': return `changed parameter ${e.param} to ${e.value}`;
    default: return e.action;
  }
}

/** Replay mode: the session log beside the steps, with the entries for the step on show marked. */
function SessionList() {
  const session = useReplayStore((s) => s.session);
  const display = useRunStore((s) => s.display);
  const step = display?.step;
  const onStep = session.filter((e) => e.step === step).length;
  return (
    <div className="list" data-testid="session-list">
      <p className="list__head">
        {session.length} logged action{session.length === 1 ? '' : 's'}
        {step !== undefined && step >= 0 ? `; ${onStep} applied to step ${step}` : ''}
      </p>
      {session.map((e, i) => (
        // Entries have no id; their order is the log's.
        <div key={i} className={`list__row ${e.step === step ? 'list__row--on' : ''}`} data-testid="session-entry" data-role={e.role}
             data-step={e.step} data-current={e.step === step ? 'true' : 'false'}>
          <span className="tag">step {e.step}</span>
          <span className="mono muted" title={e.at}>{Number.isNaN(Date.parse(e.at)) ? e.at : timeOf.format(new Date(e.at))}</span>
          <span><strong>{e.role || 'no role'}</strong> {describeAction(e)}</span>
        </div>
      ))}
    </div>
  );
}

export default function Results() {
  const history = useRunStore((s) => s.history);
  const eventsByStep = useRunStore((s) => s.eventsByStep);
  const runError = useRunStore((s) => s.error);
  const validation = useDiagramStore((s) => s.validation);
  const runErrors = useDiagramStore((s) => s.runErrors);
  const replay = useReplayStore(replayActive);
  const compare = useReplayStore((s) => s.compare);
  const session = useReplayStore((s) => s.session);
  const exporting = useReplayStore((s) => s.video.status === 'recording');
  const sweepShown = useSweepStore((s) => s.show);
  const sweepAny = useSweepStore((s) => s.status !== 'idle');
  const series = useSeries();
  const [mode, setMode] = useState('chart');
  const [tab, setTab] = useState('events');
  const [hidden, setHidden] = useState(() => new Set());
  const compareHistory = compare && !compare.error ? compare.history : null;

  // One row per step; a compared recording adds its values under `<id>~cmp`, over the union of steps.
  const rows = useMemo(() => {
    const valueOf = (h, s) => (s.kind === 'pool' ? poolTotal(h.amounts?.[s.id]) : h.registers?.[s.id]);
    const bySteps = new Map();
    for (const h of history) {
      const row = { step: h.step };
      for (const s of series) row[s.id] = valueOf(h, s);
      bySteps.set(h.step, row);
    }
    if (compareHistory) {
      for (const h of compareHistory) {
        const row = bySteps.get(h.step) || { step: h.step };
        for (const s of series) row[`${s.id}${CMP}`] = valueOf(h, s);
        bySteps.set(h.step, row);
      }
    }
    return [...bySteps.values()].sort((a, b) => a.step - b.step);
  }, [history, series, compareHistory]);

  const violations = useMemo(() => {
    const out = [];
    for (const list of Object.values(eventsByStep)) for (const e of list) if (e.kind === 'violation') out.push(e);
    return out.sort((a, b) => a.step - b.step);
  }, [eventsByStep]);

  // Series past the eighth start hidden; the reader can turn them on.
  useEffect(() => {
    setHidden((h) => {
      const next = new Set([...h].filter((id) => series.some((s) => s.id === id)));
      for (const s of series) if (s.overflow && !h.has(s.id)) next.add(s.id);
      return next;
    });
  }, [series]);

  const errors = useMemo(() => uniqueErrors(runErrors, validation.errors), [runErrors, validation.errors]);
  const errorCount = replay ? 0 : errors.length + (runError && !runErrors.length ? 1 : 0);
  const prevErrors = useRef(0);
  useEffect(() => {
    if (errorCount > 0 && prevErrors.current === 0) setTab('errors');
    prevErrors.current = errorCount;
  }, [errorCount]);
  // A tab that does not exist in this mode falls back to the events.
  const shownTab = (tab === 'errors' && replay) || (tab === 'session' && !(replay && session.length)) ? 'events' : tab;

  const toggle = (id) => setHidden((h) => { const n = new Set(h); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const showSweep = !replay && sweepShown && sweepAny;
  const chartMode = exporting ? 'chart' : mode;

  return (
    <section className="results" aria-label="Results">
      <div className="results__main">
        <div className="results__bar">
          {!replay && sweepAny ? (
            <div className="seg seg--small" role="tablist" aria-label="Results to show">
              <button type="button" className={`seg__btn ${!showSweep ? 'seg__btn--on' : ''}`} onClick={() => useSweepStore.getState().setShow(false)} data-testid="results-view-run">Run</button>
              <button type="button" className={`seg__btn ${showSweep ? 'seg__btn--on' : ''}`} onClick={() => useSweepStore.getState().setShow(true)} data-testid="results-view-sweep">Sweep</button>
            </div>
          ) : null}
          <h2 className="panel-title">{showSweep ? 'Runs overlaid' : 'Pools and registers over steps'}</h2>
          {!showSweep && (
            <div className="seg seg--small">
              <button type="button" className={`seg__btn ${chartMode === 'chart' ? 'seg__btn--on' : ''}`} onClick={() => setMode('chart')}>Chart</button>
              <button type="button" className={`seg__btn ${chartMode === 'table' ? 'seg__btn--on' : ''}`} onClick={() => setMode('table')} data-testid="results-table">Table</button>
            </div>
          )}
          {!showSweep && <Scrubber />}
        </div>
        {showSweep ? <SweepView />
          : !history.length
            ? <p className="muted pad">Step or run the diagram to plot every pool and register here.</p>
            : !series.length
              ? <p className="muted pad">The diagram has no pools or registers to plot.</p>
              : chartMode === 'chart'
                ? <Chart series={series} rows={rows} hidden={hidden} toggle={toggle} compareTitle={compareHistory ? compare.title : null} />
                : <Table series={series} rows={rows} />}
      </div>
      <div className="results__side">
        <div className="tabs" role="tablist">
          <button type="button" role="tab" aria-selected={shownTab === 'events'} className={`tabs__btn ${shownTab === 'events' ? 'tabs__btn--on' : ''}`} onClick={() => setTab('events')} data-testid="tab-events">Events</button>
          <button type="button" role="tab" aria-selected={shownTab === 'violations'} className={`tabs__btn ${shownTab === 'violations' ? 'tabs__btn--on' : ''}`} onClick={() => setTab('violations')} data-testid="tab-violations">
            Violations{violations.length ? <span className="badge badge--warn">{violations.length}</span> : null}
          </button>
          {replay && session.length > 0 && (
            <button type="button" role="tab" aria-selected={shownTab === 'session'} className={`tabs__btn ${shownTab === 'session' ? 'tabs__btn--on' : ''}`} onClick={() => setTab('session')} data-testid="tab-session">
              Session<span className="badge">{session.length}</span>
            </button>
          )}
          {!replay && (
            <button type="button" role="tab" aria-selected={shownTab === 'errors'} className={`tabs__btn ${shownTab === 'errors' ? 'tabs__btn--on' : ''}`} onClick={() => setTab('errors')} data-testid="tab-errors">
              Errors{errorCount ? <span className="badge badge--error">{errorCount}</span> : null}
            </button>
          )}
        </div>
        <div className="tabs__panel">
          {shownTab === 'events' && <EventList />}
          {shownTab === 'violations' && <Violations violations={violations} />}
          {shownTab === 'session' && <SessionList />}
          {shownTab === 'errors' && <Errors errors={errors} />}
        </div>
      </div>
    </section>
  );
}
